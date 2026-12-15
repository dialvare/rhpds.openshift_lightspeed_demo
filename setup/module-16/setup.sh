#!/usr/bin/env bash
# Deploys the simulated infrastructure for the module-16 appendix:
#   - a SAN storage array (management API, stand-in CSI driver, MCP server)
#   - an incident management platform (API + MCP server)
#   - the san-gold StorageClass and the RBAC the lab needs
# Images are built on the bastion and pushed to the cluster's internal registry.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "== Module 16 setup: simulated storage array and incident platform =="

if ! command -v oc >/dev/null 2>&1; then
    echo "ERROR: the oc CLI is required but not installed." >&2
    exit 1
fi
if ! oc whoami >/dev/null 2>&1; then
    echo "ERROR: not logged in to the cluster. Run 'oc login' first." >&2
    exit 1
fi

if ! command -v podman >/dev/null 2>&1; then
    echo "-- Installing podman"
    sudo dnf install -y podman
fi

echo "-- Creating the lab namespaces"
oc apply -f - <<'EOF'
apiVersion: v1
kind: Namespace
metadata:
  name: lightspeed-demo
---
apiVersion: v1
kind: Namespace
metadata:
  name: mcp-servers
EOF

echo "-- Exposing the internal image registry"
oc patch configs.imageregistry.operator.openshift.io cluster \
    --type merge -p '{"spec":{"defaultRoute":true}}' > /dev/null
until oc get route default-route -n openshift-image-registry >/dev/null 2>&1; do
    echo "   waiting for the default route to be created..."
    sleep 5
done
oc rollout status deployment/image-registry \
    -n openshift-image-registry --timeout=180s
REGISTRY=$(oc get route default-route -n openshift-image-registry \
    -o jsonpath='{.spec.host}')
TOKEN=$(oc create token builder -n lightspeed-demo --duration=8h)
podman login -u builder -p "$TOKEN" "$REGISTRY" > /dev/null

push_with_retries() {
    local image="$1" attempt
    for attempt in 1 2 3; do
        if podman push "$image"; then
            return 0
        fi
        echo "   push of $image failed (attempt $attempt/3), retrying in 15s..."
        sleep 15
    done
    echo "ERROR: could not push $image after 3 attempts." >&2
    return 1
}

echo "-- Building and pushing the container images"
podman build -t storage-mcp-server:latest "$SCRIPT_DIR/src/storage-mcp"
podman build -t ticketing-mcp-server:latest "$SCRIPT_DIR/src/ticketing-mcp"
podman tag storage-mcp-server:latest "$REGISTRY/lightspeed-demo/storage-mcp-server:latest"
podman tag ticketing-mcp-server:latest "$REGISTRY/lightspeed-demo/ticketing-mcp-server:latest"
push_with_retries "$REGISTRY/lightspeed-demo/storage-mcp-server:latest"
push_with_retries "$REGISTRY/lightspeed-demo/ticketing-mcp-server:latest"

echo "-- Deploying the simulated infrastructure"
oc apply -f "$SCRIPT_DIR/manifests/infrastructure.yaml"
# The CSI driver stand-in runs privileged (it SELinux-labels the directories
# it provisions volumes from), so its service account needs the privileged SCC.
oc adm policy add-scc-to-user privileged -z san-csi-sim -n mcp-servers 2>/dev/null || true

echo "-- Waiting for the deployments to become ready"
for deployment in san-array-api storage-mcp-server csi-sim incident-api ticketing-mcp-server; do
    oc wait --for=condition=Available "deployment/$deployment" \
        -n mcp-servers --timeout=300s
done

echo "-- Linking the dashboards into the web console"
INCIDENT_URL="https://$(oc get route incident-dashboard -n mcp-servers \
    -o jsonpath='{.spec.host}')"
STORAGE_URL="https://$(oc get route storage-dashboard -n mcp-servers \
    -o jsonpath='{.spec.host}')"
oc apply -f - <<EOF
apiVersion: console.openshift.io/v1
kind: ConsoleLink
metadata:
  name: incident-dashboard
spec:
  href: ${INCIDENT_URL}
  location: ApplicationMenu
  applicationMenu:
    section: OpenShift Lightspeed Demo
    name: 🎫 Incident management
  text: 🎫 Incident management
EOF
oc apply -f - <<EOF
apiVersion: console.openshift.io/v1
kind: ConsoleLink
metadata:
  name: storage-dashboard
spec:
  href: ${STORAGE_URL}
  location: ApplicationMenu
  applicationMenu:
    section: OpenShift Lightspeed Demo
    name: 🗄️ Storage arrays
  text: 🗄️ Storage arrays
EOF

cat <<'EOF'

Setup complete. Created:

  mcp-servers namespace:
    - san-array-api         management API of the simulated SAN array cab-7
    - storage-mcp-server    MCP integration server for the array (not yet federated)
    - csi-sim               the array vendor's CSI driver stand-in
    - incident-api          stand-in incident management platform, with a
                            dashboard exposed at its route and linked into
                            the web console's Applications menu
    - ticketing-mcp-server  MCP integration server for tickets (not yet federated)
  lightspeed-demo namespace:
    - the san-gold StorageClass (backed by array cab-7, pool gold-01)
    - image-puller grants for the mcp-servers and openshift-lightspeed
      service accounts
  cluster:
    - the internal image registry is exposed via its default route

Continue with section 1 of module 16 in the lab guide.
EOF
