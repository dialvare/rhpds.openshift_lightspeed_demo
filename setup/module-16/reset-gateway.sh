#!/usr/bin/env bash
# Unwires the module-13/14 gateway configuration (authentication, rate
# limiting, guardrails) so the gateway accepts every caller, as the module-16
# AgenticRun requires. Idempotent: safe to run whether or not modules 13/14
# were applied.
set -euo pipefail

echo "== Module 16: resetting the MCP gateway to its module-12 state =="

if ! command -v oc >/dev/null 2>&1; then
    echo "ERROR: the oc CLI is required but not installed." >&2
    exit 1
fi
if ! oc whoami >/dev/null 2>&1; then
    echo "ERROR: not logged in to the cluster. Run 'oc login' first." >&2
    exit 1
fi

echo "-- Deleting the module-13 AuthPolicy and RateLimitPolicy resources"
oc delete authpolicy --all -n mcp-system --ignore-not-found
oc delete ratelimitpolicy --all -n mcp-system --ignore-not-found

echo "-- Unwiring the module-14 guardrails"
oc delete nemoguardrails nemo-guardrails -n mcp-system --ignore-not-found
oc delete secret mcp-gateway-guardrails -n mcp-system --ignore-not-found
oc annotate mcpgatewayextension mcp-gateway-extension -n mcp-system \
    mcp.kuadrant.io/guardrails-ref- --overwrite

echo "-- Waiting for the registered MCP servers to report Ready"
oc wait --for=condition=Ready mcpsr --all -n mcp-servers --timeout=300s

echo "-- Restarting the gateway so it serves the full catalog again"
GATEWAY_DEPLOYMENTS=$(oc get deployments -n mcp-system -o name | grep -E '^deployment(\.apps)?/mcp-gateway' || true)
if [ -z "$GATEWAY_DEPLOYMENTS" ]; then
    echo "ERROR: no mcp-gateway deployment found in mcp-system. Complete module 12 first." >&2
    exit 1
fi
for deployment in $GATEWAY_DEPLOYMENTS; do
    oc rollout restart "$deployment" -n mcp-system
    oc rollout status "$deployment" -n mcp-system --timeout=300s
done

echo "Done. The gateway now accepts every caller."
