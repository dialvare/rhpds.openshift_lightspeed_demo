import os
import shutil
import subprocess
import time
from datetime import datetime, timezone

import requests

TOKEN_PATH = "/var/run/secrets/kubernetes.io/serviceaccount/token"
CA_PATH = "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"

NAMESPACE = os.environ.get("NAMESPACE", "lightspeed-demo")
STORAGE_CLASS = os.environ.get("STORAGE_CLASS", "san-gold")
POOL = os.environ.get("POOL", "gold-01")
ARRAY = os.environ.get("ARRAY", "cab-7")
NODE_NAME = os.environ["NODE_NAME"]
HOST_PATH_ROOT = os.environ.get("HOST_PATH_ROOT", "/var/lib/san-sim")
STORAGE_API = os.environ.get(
    "STORAGE_API", "http://san-array-api.mcp-servers.svc.cluster.local:8080")
STORAGE_API_KEY = os.environ["STORAGE_API_KEY"]
POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL", "20"))

KUBE = "https://kubernetes.default.svc"


def kube_headers():
    with open(TOKEN_PATH) as token_file:
        token = token_file.read().strip()
    return {"Authorization": f"Bearer {token}"}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_pool():
    response = requests.get(
        f"{STORAGE_API}/pools/{POOL}",
        headers={"X-API-Key": STORAGE_API_KEY},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def pending_pvcs():
    response = requests.get(
        f"{KUBE}/api/v1/namespaces/{NAMESPACE}/persistentvolumeclaims",
        headers=kube_headers(), verify=CA_PATH, timeout=10,
    )
    response.raise_for_status()
    pvcs = response.json().get("items", [])
    return [
        pvc for pvc in pvcs
        if pvc["spec"].get("storageClassName") == STORAGE_CLASS
        and pvc.get("status", {}).get("phase") == "Pending"
        and not pvc["spec"].get("volumeName")
    ]


def ensure_event(pvc, reason, message):
    pvc_name = pvc["metadata"]["name"]
    event_name = f"{pvc_name}.san-{reason.lower()}"
    body = {
        "apiVersion": "v1",
        "kind": "Event",
        "metadata": {"name": event_name, "namespace": NAMESPACE},
        "involvedObject": {
            "kind": "PersistentVolumeClaim",
            "name": pvc_name,
            "namespace": NAMESPACE,
            "apiVersion": "v1",
            "uid": pvc["metadata"]["uid"],
        },
        "reason": reason,
        "type": "Warning" if reason == "ProvisioningFailed" else "Normal",
        "message": message,
        "source": {"component": "san-csi-sim"},
        "firstTimestamp": now(),
        "lastTimestamp": now(),
        "count": 1,
    }
    response = requests.post(
        f"{KUBE}/api/v1/namespaces/{NAMESPACE}/events",
        headers=kube_headers(), json=body, verify=CA_PATH, timeout=10,
    )
    if response.status_code == 409:
        existing = requests.get(
            f"{KUBE}/api/v1/namespaces/{NAMESPACE}/events/{event_name}",
            headers=kube_headers(), verify=CA_PATH, timeout=10,
        )
        existing.raise_for_status()
        if existing.json()["involvedObject"].get("uid") != pvc["metadata"]["uid"]:
            # A PVC with the same name was deleted and recreated: the stale
            # event still points at the old object, so replace it.
            stale = requests.delete(
                f"{KUBE}/api/v1/namespaces/{NAMESPACE}/events/{event_name}",
                headers=kube_headers(), verify=CA_PATH, timeout=10,
            )
            stale.raise_for_status()
            response = requests.post(
                f"{KUBE}/api/v1/namespaces/{NAMESPACE}/events",
                headers=kube_headers(), json=body, verify=CA_PATH, timeout=10,
            )
            if response.status_code not in (200, 201):
                print(f"event creation failed: {response.status_code} "
                      f"{response.text}", flush=True)
        else:
            count = existing.json().get("count", 1) + 1
            patched = requests.patch(
                f"{KUBE}/api/v1/namespaces/{NAMESPACE}/events/{event_name}",
                headers={**kube_headers(),
                         "Content-Type": "application/merge-patch+json"},
                json={"count": count, "lastTimestamp": now(), "message": message},
                verify=CA_PATH, timeout=10,
            )
            patched.raise_for_status()
    elif response.status_code not in (200, 201):
        print(f"event creation failed: {response.status_code} {response.text}",
              flush=True)


def prepare_host_dir(pvc_name):
    # The virt-launcher pod is SELinux-confined and kubelet never relabels
    # hostPath-backed volumes, so the driver labels the directory itself.
    # Without this, qemu cannot open the disk image it creates in the volume.
    path = f"{HOST_PATH_ROOT}/{pvc_name}"
    os.makedirs(path, exist_ok=True)
    subprocess.run(
        ["chcon", "-R", "system_u:object_r:container_file_t:s0", path],
        check=True, timeout=30,
    )


def create_pv(pvc):
    pvc_name = pvc["metadata"]["name"]
    pv_name = f"san-{pvc_name}"
    response = requests.get(
        f"{KUBE}/api/v1/persistentvolumes/{pv_name}",
        headers=kube_headers(), verify=CA_PATH, timeout=10,
    )
    if response.status_code == 200:
        pv = response.json()
        if (pv.get("spec", {}).get("claimRef", {}).get("uid")
                == pvc["metadata"]["uid"]
                and pv.get("status", {}).get("phase") == "Bound"):
            return
        # A stale volume from a previous claim of the same name: the built-in
        # hostPath reclaim deleter cannot remove our paths, so it lingers in
        # Released/Failed state. A real CSI driver owns volume deletion —
        # delete the object and the backing directory, then provision fresh.
        stale = requests.delete(
            f"{KUBE}/api/v1/persistentvolumes/{pv_name}",
            headers=kube_headers(), verify=CA_PATH, timeout=10,
        )
        stale.raise_for_status()
        shutil.rmtree(f"{HOST_PATH_ROOT}/{pvc_name}", ignore_errors=True)
        for _ in range(30):
            check = requests.get(
                f"{KUBE}/api/v1/persistentvolumes/{pv_name}",
                headers=kube_headers(), verify=CA_PATH, timeout=10,
            )
            if check.status_code == 404:
                break
            time.sleep(1)
        else:
            raise RuntimeError(f"stale PV {pv_name} was not deleted in time")
    prepare_host_dir(pvc_name)
    pv = {
        "apiVersion": "v1",
        "kind": "PersistentVolume",
        "metadata": {"name": pv_name},
        "spec": {
            "capacity": {"storage": pvc["spec"]["resources"]["requests"]["storage"]},
            "accessModes": pvc["spec"]["accessModes"],
            "persistentVolumeReclaimPolicy": "Delete",
            "storageClassName": STORAGE_CLASS,
            "hostPath": {
                "path": f"/var/lib/san-sim/{pvc_name}",
                "type": "DirectoryOrCreate",
            },
            "nodeAffinity": {
                "required": {
                    "nodeSelectorTerms": [{
                        "matchExpressions": [{
                            "key": "kubernetes.io/hostname",
                            "operator": "In",
                            "values": [NODE_NAME],
                        }]
                    }]
                }
            },
        },
    }
    response = requests.post(
        f"{KUBE}/api/v1/persistentvolumes",
        headers=kube_headers(), json=pv, verify=CA_PATH, timeout=10,
    )
    if response.status_code not in (200, 201):
        print(f"PV creation failed: {response.status_code} {response.text}", flush=True)
        return
    ensure_event(
        pvc, "ProvisioningSucceeded",
        f"Volume {pv_name} provisioned from pool {POOL} on array {ARRAY}.",
    )


def reconcile():
    pool = get_pool()
    for pvc in pending_pvcs():
        pvc_name = pvc["metadata"]["name"]
        if pool["free_tb"] > 0:
            create_pv(pvc)
        else:
            ensure_event(
                pvc, "ProvisioningFailed",
                f'failed to provision volume with StorageClass "{STORAGE_CLASS}": '
                f"rpc error: array {ARRAY} pool {POOL}: insufficient free capacity "
                f"({pool['used_tb']} TiB used of {pool['total_tb']} TiB)",
            )


if __name__ == "__main__":
    while True:
        try:
            reconcile()
        except Exception as error:
            print(f"reconcile failed: {error}", flush=True)
        time.sleep(POLL_INTERVAL)
