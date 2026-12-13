{{/* Role eligibility is independent of Spot availability and the untainted default pool. */}}
{{- define "outsystems.placement" -}}
nodeSelector:
  kubernetes.io/os: {{ .os }}
  kubernetes.io/arch: amd64
  outsystems.astrivant.com/class: {{ .role }}
tolerations:
  - key: outsystems.astrivant.com/class
    operator: Equal
    value: {{ .role }}
    effect: NoSchedule
{{- end -}}

{{/*
Validate the chart root's values before resource bodies, independent of template path depth.
Input: the chart root with its merged Values. Output: empty text; invalid inputs abort rendering.
*/}}
{{- define "outsystems.validate" -}}
{{- include "outsystems.validateLoad" . }}
{{- if .Values.workloads.enabled }}
{{- if not (regexMatch "@sha256:[a-f0-9]{64}$" .Values.iis.image) }}
{{- fail "iis.image requires an immutable published Windows image digest" }}
{{- end }}
{{- if and (ne .Values.iis.runtime.workerProcesses "auto") (gt (int .Values.iis.runtime.workerProcesses) (int .Values.iis.runtime.maxWorkerProcesses)) }}
{{- fail "The fixed IIS worker count exceeds its configured process ceiling" }}
{{- end }}
{{- if gt (add (mul (add .Values.iis.read.maxReplicas .Values.iis.write.maxReplicas (mul 2 .Values.iis.surge)) .Values.iis.connectionPool) .Values.sql.reservedConnections) (int .Values.sql.connectionBudget) }}
{{- fail "IIS HPA ceilings plus rollout surge exceed the reviewed SQL connection budget" }}
{{- end }}
{{- end }}
{{- if or (gt (int .Values.iis.runtime.admission.minimum) (int .Values.iis.runtime.admission.initial)) (gt (int .Values.iis.runtime.admission.minimum) (int .Values.iis.connectionPool)) }}
{{- fail "IIS admission minimum must fit the initial target and pod SQL budget" }}
{{- end }}
{{- if or .Values.keda.crds.install (index .Values "external-secrets").installCRDs (index .Values "kube-prometheus-stack").crds.enabled }}
{{- fail "Disable dependency CRD installation; use this chart's native definitions or the existing bootstrap owner" }}
{{- end }}
{{- if and .Values.workloads.enabled .Values.iisAutoscaling.prometheus.enabled (eq .Values.iisAutoscaling.mode "keda") }}
{{- $_ := required "iisAutoscaling.prometheus.serverAddress requires the external metrics source" .Values.iisAutoscaling.prometheus.serverAddress }}
{{- $_ := required "iisAutoscaling.prometheus.readQuery requires one read pressure signal" .Values.iisAutoscaling.prometheus.readQuery }}
{{- $_ := required "iisAutoscaling.prometheus.writeQuery requires one write pressure signal" .Values.iisAutoscaling.prometheus.writeQuery }}
{{- if le (float64 .Values.iisAutoscaling.prometheus.threshold) 0.0 }}
{{- fail "The Prometheus autoscaling threshold must be positive" }}
{{- end }}
{{- end }}
{{- if .Values.secrets.bootstrapSealed.enabled }}
{{- $_ := required "The SQL bootstrap requires namespace-bound encrypted token data" .Values.secrets.bootstrapSealed.sqlEncryptedData.token }}
{{- $_ := required "The IIS bootstrap requires namespace-bound encrypted token data" .Values.secrets.bootstrapSealed.iisEncryptedData.token }}
{{- if eq .Values.namespaces.sql .Values.namespaces.iis }}
{{- fail "Sealed bootstrap references require distinct owned IIS and SQL namespaces" }}
{{- end }}
{{- end }}
{{- if .Values.sql.enabled }}
{{- if or (not .Values.sql.acceptEula) (not (regexMatch "@sha256:[a-f0-9]{64}$" .Values.sql.image)) }}
{{- fail "SQL requires explicit EULA acceptance and an immutable reviewed image digest" }}
{{- end }}
{{- end }}
{{- if and .Values.secrets.enabled (eq .Values.secrets.bootstrapSecret .Values.secrets.targetSecret) }}
{{- fail "Bootstrap and runtime credential Secrets require separate owners and names" }}
{{- end }}

{{- if and .Values.sql.enabled .Values.backups.enabled }}
{{- $backup := .Values.backups }}
{{- $_ := required "backups.image requires an immutable backup worker image" $backup.image }}
{{- $_ := required "backups.storage.bucket requires the dedicated archive bucket" $backup.storage.bucket }}
{{- $_ := required "backups.serviceAccount.gcpEmail requires the Terraform backup identity" $backup.serviceAccount.gcpEmail }}
{{- end }}
{{- end -}}

{{- define "outsystems.validateLoad" -}}
{{- if .Values.load.enabled }}
{{- if not (regexMatch "@sha256:[a-f0-9]{64}$" .Values.load.image) }}
{{- fail "load.image requires an immutable benchmark image digest" }}
{{- end }}
{{- $_ := required "load.configurationSecret requires explicit endpoint and capacity configuration" .Values.load.configurationSecret }}
{{- $profile := .Files.Get (printf "files/load/%s.json" .Values.load.profile) }}
{{- if empty $profile }}{{- fail "load.profile requires a bundled finite profile" }}{{- end }}
{{- $parsed := fromJson $profile }}
{{- range $parsed.stages }}
{{- if and (lt (float64 .read_fraction) 1.0) (not $.Values.load.allowWrites) }}
{{- fail "Write load requires load.allowWrites and an isolated fixture" }}
{{- end }}
{{- end }}
{{- end }}
{{- end -}}
