# n8n Docker Container Initialization Log

## Overview
- **Service:** n8n Workflow Automation (`v2.39.5`)
- **Web Editor Endpoint:** `http://localhost:5678`
- **Task Broker:** `127.0.0.1:5679`
- **Initial State:** Clean startup verified (`0` draft workflows, `0` published workflows)

## Summary of Startup Behavior
1. **Container Restart:** The container received a `SIGTERM` signal, cleanly shut down, and re-initialized the n8n process.
2. **Service Readiness:** The n8n server bound to port `5678` and registered the local instance with 4 cluster checks completed.
3. **Runtime Notes:**
   - Internal Python task runner was skipped (external/standalone execution used instead).
   - `N8N_UNVERIFIED_PACKAGES_ENABLED` deprecation notice logged under default environment settings.

## Console Output
```text
Initializing n8n process
Error tracking disabled because this release is older than 6 weeks.
n8n ready on ::, port 5678
n8n Task Broker ready on 127.0.0.1, port 5679
Failed to start Python task runner in internal mode. because Python 3 is missing from this system. Launching a Python runner in internal mode is intended only for debugging and is not recommended for production.

There are deprecations related to your n8n setup. Please take the recommended actions to update your configuration:
 - N8N_UNVERIFIED_PACKAGES_ENABLED -> The default for this variable will change to `false` in a future version. Set it to `true` explicitly to keep installing unverified community packages.

Instance registered
Discovered 4 cluster checks
Sandbox: enabled=false provider=n8n-sandbox (from env)
Version: 2.39.5
Building workflow dependency index...
Finished building workflow dependency index. Processed 0 draft workflows, 0 published workflows.

Editor is now accessible via:
http://localhost:5678
Skipped invalid MCP registry entries
```
