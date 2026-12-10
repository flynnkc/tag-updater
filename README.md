# Tag Updater

A script to update tag defaults in OCI

## Prerequisites

- [Defined Tags](https://docs.oracle.com/en-us/iaas/Content/Tagging/Tasks/managingtagsandtagnamespaces.htm#workdefined) to update

For OCI Functions:

- An OCI Functions development environment (local, cloud shell, OCI code editor)
- A [Dynamic Group](https://docs.oracle.com/en-us/iaas/Content/Identity/Tasks/managingdynamicgroups.htm) with rules to include the Function in the group membership

For OKE:

- A container environment, such as Docker or Podman
- Access to an OKE cluster
- A service account configured for OCI workload identity, or a node instance principal

## Entrypoints

The core update behavior lives in `src/modules/app.py`.

- Code-only OCI Functions uses `entrypoint.handler` from
  `function/entrypoint.py` in the deployment ZIP.

- Image-based OCI Functions uses `src/entrypoint.py` through the existing
  `func.yaml`.

    ```text
    /python/bin/fdk /function/src/entrypoint.py handler
    ```

- OKE or another container runtime uses the same entrypoint through the
  `Dockerfile`:

    ```text
    python /app/entrypoint.py
    ```

The container entrypoint runs once and exits `0` for successful updates or `1`
for validation/update failures, making it suitable for Kubernetes Jobs or
CronJobs.

## Environment Variables

#### Required

- TAG_NAMESPACE

    The [tag namespace](https://docs.oracle.com/en-us/iaas/Content/Tagging/Tasks/managingtagsandtagnamespaces.htm#workdefined)
    to be updated.

- TAG_KEY

    The [tag key](https://docs.oracle.com/en-us/iaas/Content/Tagging/Tasks/managingtagsandtagnamespaces.htm#workdefined)
    to be updated. The key must be in the selected namespace.

#### Optional

- COMPARTMENTS

    Comma-delimited list of compartment OCIDs to update. When omitted, the
    tenancy root compartment is used.

- LOG_LEVEL

    Log level for Function or container logs. Defaults to `INFO`.

    Supported values:

    - `CRITICAL`
    - `ERROR`
    - `WARNING`
    - `INFO`
    - `DEBUG`

    At `INFO`, logs show the selected authentication type and regions, target
    compartments, namespace resolution, scanned and matching tag-default counts
    per compartment, each successful update and its value, and final matched,
    updated, and error counts. The run result includes its status and elapsed
    time. Runs with no matching defaults explicitly report that no updates were
    needed. `DEBUG` also includes update attempts and matching default IDs.

- OCI_LOG_ID

    OCID of an existing OCI custom log that should also receive application
    logs. When omitted, logs continue to be written only to the Function or
    container standard output. The configured OCI signer is used for log
    ingestion, and logs are sent with source `tag-updater`.

    The workload principal needs permission to push log content in the
    compartment that contains this custom log:

    ```text
    Allow <principal> to use log-content in compartment <log-compartment>
    ```

- OCI_LOG_REGION

    Region of the custom log. Defaults to the OCI signer region. Set this when
    the log is in a different region, particularly if `OCI_IDENTITY_REGION`
    points at the tenancy home region for tag updates.

- DAYS

    Number of days to add to the current date when setting the tag default
    value. Defaults to `90`.

- OCI_SIGNER

    Optional OCI signer selection. Defaults to `AUTO`.

    Supported values:

    - `AUTO`
    - `RESOURCE_PRINCIPAL`
    - `INSTANCE_PRINCIPAL`
    - `WORKLOAD_IDENTITY`

    `AUTO` preserves the OCI Functions resource-principal flow when Functions
    resource principal variables are present, uses OKE workload identity when
    Kubernetes service variables are present, and otherwise falls back to the
    original resource-principal behavior.

- OCI_TENANCY_ID

    Tenancy OCID override. Optional when the signer exposes the tenancy OCID or
    the generated security token includes a tenancy claim. Required when tenancy
    cannot be derived from the selected signer.

- OCI_IDENTITY_REGION

    OCI region used for Identity/IAM API calls. Set this to the tenancy home
    region when the workload runs from another region, because IAM updates such
    as tag default updates must be sent to the home region endpoint. If omitted,
    the signer region is used.

- OCI_HOME_REGION

    Alias for `OCI_IDENTITY_REGION`.

#### Runtime-provided

These are normally provided by OCI Functions, Kubernetes, or the OCI SDK signer
flow rather than configured manually for every deployment.

- OCI_RESOURCE_PRINCIPAL_VERSION

    Provided by OCI Functions resource-principal environments. When
    `OCI_SIGNER=AUTO`, its presence selects `RESOURCE_PRINCIPAL`.

- KUBERNETES_SERVICE_HOST

    Provided by Kubernetes pods. When `OCI_SIGNER=AUTO`, its presence selects
    `WORKLOAD_IDENTITY` if resource-principal variables are not present.

- OCI_RESOURCE_PRINCIPAL_REGION

    OCI region used when the signer does not expose region directly. For OKE
    workload identity deployments, set this to the target OCI region.

## Deployment

### OCI Functions

#### Code-only deployment

Use Python 3.12 with pip to build a ZIP for a single-architecture OCI Functions
application. Choose the argument that matches the application's shape.

| OCI Functions application shape | Build command |
| --- | --- |
| `GENERIC_X86` | `python3.12 scripts/build_code_only.py x86_64` |
| `GENERIC_ARM` | `python3.12 scripts/build_code_only.py aarch64` |

The builder writes `tmp/tag-updater-<architecture>.zip`. It packages the
handler and application under `function/` and Linux-compatible dependencies
under `python/`. The managed runtime provides the Python FDK.
[Oracle's Python archive requirements](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functions-codeonly-python.htm)

1. Open the OCI Functions application in the Console. On the **Functions** tab,
   select **Create from archive**.
2. Upload the ZIP to Object Storage and select the object as the archive source.
   Grant the Functions application resource principal read access to the
   object. The bundled OCI SDK typically puts the ZIP above the Console's
   25 MB limit for direct uploads.
   [Oracle's archive limits and IAM policy](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functions-codeonly-about.htm)
3. Select the Python 3.12 managed runtime (`python312.ol9`), enter
   `entrypoint.handler` as the handler, and set memory to 256 MB. Create the
   function, then apply the IAM and configuration below before invoking it.
   [Oracle's creation instructions](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functions-codeonly-creating.htm)

To migrate an image-based function, create a new code-only function, copy the
function configuration, and update any dynamic group rules or schedules that
reference the old function OCID. To update an existing code-only function,
rebuild the ZIP and replace its archive in the Console.
[Oracle's update instructions](https://docs.oracle.com/en-us/iaas/Content/Functions/Tasks/functions-codeonly-updating.htm)

#### Image-based deployment

Use the existing `func.yaml` to build and deploy an image-based OCI Function.

#### IAM and configuration

Function IAM policies:

```text
Allow dynamic-group tag_update_dg to manage tag-defaults in tenancy
Allow dynamic-group tag_update_dg to use tag-namespaces in tenancy
Allow any-user to manage functions-family in tenancy where all {request.principal.type='resourceschedule',request.principal.id='ocid1.resourceschedule...'}
```

(Optional) If using OCI Logging for Custom Log ingestion:

```text
Allow dynamic-group tag_update_dg to use log-content in compartment <log-compartment>
```

Function configuration should include at least:

```text
TAG_NAMESPACE=<tag-namespace>
TAG_KEY=<tag-key>
```

Optional Function configuration:

```text
COMPARTMENTS=<compartment-ocid-1>,<compartment-ocid-2>
DAYS=90
LOG_LEVEL=INFO
OCI_SIGNER=AUTO
OCI_LOG_ID=<custom-log-ocid>
OCI_LOG_REGION=<custom-log-region>
```

`OCI_SIGNER=AUTO` preserves the original OCI Functions resource-principal
behavior when resource-principal environment variables are present.

### OKE CronJob

Use the `Dockerfile` and `entrypoint.py` entrypoint to run this project as a
Kubernetes CronJob on OKE.

#### Build and push the image

Build and push the container image for the same CPU architecture as your OKE
worker nodes. For example, arm64 OKE nodes need a `linux/arm64` image:

```sh
export OCIR_REGION=<region-key>
export OCIR_NAMESPACE=<tenancy-namespace>
export OCIR_REPOSITORY=<repo-name>
export IMAGE_TAG=0.1.14
export IMAGE_PLATFORM=linux/arm64

docker buildx build \
  --platform ${IMAGE_PLATFORM} \
  -t ${OCIR_REGION}.ocir.io/${OCIR_NAMESPACE}/${OCIR_REPOSITORY}/tag-updater:${IMAGE_TAG} \
  --push \
  .
```

Use `IMAGE_PLATFORM=linux/amd64` for amd64 worker nodes. For a mixed-node
cluster, publish a multi-architecture image:

```sh
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t ${OCIR_REGION}.ocir.io/${OCIR_NAMESPACE}/${OCIR_REPOSITORY}/tag-updater:${IMAGE_TAG} \
  --push \
  .
```

An `exec /usr/local/bin/python: exec format error` pod failure means the image
architecture does not match the node architecture. Check nodes with
`kubectl get nodes -o wide`, rebuild the image for the reported architecture,
and use a new tag or set `imagePullPolicy: Always` while testing so the cluster
does not reuse a cached image.

If the OCIR repository is private, create an image pull secret in the target
namespace. See Oracle's documentation for
[pulling images from OCIR during Kubernetes deployment](https://docs.oracle.com/en-us/iaas/Content/Registry/Tasks/registrypullingimagesfromocir.htm).

```sh
kubectl create namespace tag-updater

kubectl create secret docker-registry ocir-pull-secret \
  --namespace tag-updater \
  --docker-server=${OCIR_REGION}.ocir.io \
  --docker-username='<tenancy-namespace>/<username>' \
  --docker-password='<auth-token>' \
  --docker-email='<email-address>'
```

For OKE workload identity, use an enhanced OKE cluster and grant the workload
identity access to OCI resources. Oracle's
[workload identity documentation](https://docs.oracle.com/en-us/iaas/Content/ContEng/Tasks/contenggrantingworkloadaccesstoresources.htm)
describes the model. The workload identity is the combination of cluster,
namespace, and service account.

Example IAM policy:

```text
Allow any-user to manage tag-defaults in tenancy where all {
  request.principal.type = 'workload',
  request.principal.namespace = 'tag-updater',
  request.principal.service_account = 'tag-updater',
  request.principal.cluster_id = '<cluster-ocid>'
}
Allow any-user to use tag-namespaces in tenancy where all {
  request.principal.type = 'workload',
  request.principal.namespace = 'tag-updater',
  request.principal.service_account = 'tag-updater',
  request.principal.cluster_id = '<cluster-ocid>'
}
```

(Optional) If using OCI Logging for Custom Log ingestion:

```text
Allow any-user to use log-content in compartment <log-compartment> where all {
  request.principal.type = 'workload',
  request.principal.namespace = 'tag-updater',
  request.principal.service_account = 'tag-updater',
  request.principal.cluster_id = '<cluster-ocid>'
}
```

#### Deploy the CronJob

Save the following templates and replace the placeholder values before applying
them.

Namespace and service account:

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: tag-updater
---
apiVersion: v1
kind: ServiceAccount
metadata:
  name: tag-updater
  namespace: tag-updater
```

Configuration:

Remove `COMPARTMENTS` to update the tenancy root compartment.

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: tag-updater-config
  namespace: tag-updater
data:
  TAG_NAMESPACE: "<tag-namespace>"
  TAG_KEY: "<tag-key>"
  COMPARTMENTS: "<compartment-ocid-1>,<compartment-ocid-2>"
  DAYS: "90"
  LOG_LEVEL: "INFO"
  OCI_LOG_ID: "<custom-log-ocid>"
  OCI_LOG_REGION: "<custom-log-region>"
  OCI_SIGNER: "WORKLOAD_IDENTITY"
  OCI_IDENTITY_REGION: "<home-region>"
  OCI_RESOURCE_PRINCIPAL_REGION: "<oci-region>"
  OCI_TENANCY_ID: "<tenancy-ocid>"
```

CronJob:

Remove `imagePullSecrets` if the image is public or your cluster can already
pull it without a Kubernetes registry secret.

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: tag-updater
  namespace: tag-updater
spec:
  schedule: "0 6 * * *"
  concurrencyPolicy: Forbid
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  jobTemplate:
    spec:
      backoffLimit: 1
      template:
        spec:
          serviceAccountName: tag-updater
          automountServiceAccountToken: true
          restartPolicy: Never
          imagePullSecrets:
            - name: ocir-pull-secret
          containers:
            - name: tag-updater
              image: <region-key>.ocir.io/<tenancy-namespace>/<repo-name>/tag-updater:0.1.13
              imagePullPolicy: IfNotPresent
              envFrom:
                - configMapRef:
                    name: tag-updater-config
```

Apply the templates:

```sh
kubectl apply -f tag-updater-namespace.yaml
kubectl apply -f tag-updater-config.yaml
kubectl apply -f tag-updater-cronjob.yaml
```

Check the CronJob and its latest run:

```sh
kubectl get cronjob tag-updater -n tag-updater
kubectl get jobs -n tag-updater
kubectl logs -n tag-updater job/<job-name>
```
