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
