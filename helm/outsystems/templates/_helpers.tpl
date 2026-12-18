{{/* Role eligibility is independent of Spot availability and the untainted default pool. */}}
{{- define "outsystems.placement" -}}
nodeSelector:
  kubernetes.io/os: {{ .os }}
  kubernetes.io/arch: amd64
  {{- if eq .os "windows" }}
  cloud.google.com/gke-windows-os-version: "2022"
  {{- end }}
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
{{- include "outsystems.validateBacking" . }}
{{- if and .Values.queued.routeTraffic (not .Values.queued.enabled) }}
{{- fail "Queued public routing requires its services to be enabled" }}
{{- end }}
{{- if .Values.workloads.enabled }}
{{- if not (regexMatch "@sha256:[a-f0-9]{64}$" .Values.iis.image) }}
{{- fail "iis.image requires an immutable published Windows image digest" }}
{{- end }}
{{- if and (ne .Values.iis.runtime.workerProcesses "auto") (gt (int .Values.iis.runtime.workerProcesses) (int .Values.iis.runtime.maxWorkerProcesses)) }}
{{- fail "The fixed IIS worker count exceeds its configured process ceiling" }}
{{- end }}
{{- $queuedConnections := 0 }}
{{- if .Values.queued.enabled }}
{{- if not (regexMatch "@sha256:[a-f0-9]{64}$" .Values.queued.image) }}
{{- fail "queued.image requires an immutable published runtime image digest" }}
{{- end }}
{{- range $role := list "read" "write" "collector" }}
{{- $tier := index $.Values.queued $role }}
{{- $_ := required "Each queued role requires its own protected configuration Secret reference" $tier.secret }}
{{- if gt (int $tier.replicas) (int $tier.maxReplicas) }}
{{- fail "Queued initial replicas must fit their KEDA ceiling" }}
{{- end }}
{{- $slots := int $tier.threads }}
{{- if eq $role "collector" }}{{- $slots = add1 $slots }}{{- end }}
{{- $queuedConnections = add $queuedConnections (mul (add $tier.maxReplicas $.Values.queued.surge) $slots) }}
{{- if $.Values.queued.autoscaling.prometheus.enabled }}
{{- $_ := required "Queued Prometheus scaling requires a scoped pressure query for each role" (index $.Values.queued.autoscaling.prometheus (printf "%sQuery" $role)) }}
{{- end }}
{{- end }}
{{- if and .Values.network.enabled (empty .Values.queued.dependencyEgress) }}
{{- fail "Queued services require explicit SQL, Kafka and cache dependency egress" }}
{{- end }}
{{- if .Values.queued.autoscaling.prometheus.enabled }}
{{- $_ := required "Queued Prometheus scaling requires its metrics endpoint" .Values.queued.autoscaling.prometheus.serverAddress }}
{{- if le (float64 .Values.queued.autoscaling.prometheus.threshold) 0.0 }}
{{- fail "Queued Prometheus pressure threshold must be positive" }}
{{- end }}
{{- end }}
{{- end }}
{{- if gt (add (mul (add .Values.iis.read.maxReplicas .Values.iis.write.maxReplicas (mul 2 .Values.iis.surge)) .Values.iis.connectionPool) .Values.sql.reservedConnections $queuedConnections) (int .Values.sql.connectionBudget) }}
{{- fail "IIS and queued ceilings plus rollout surge exceed the reviewed SQL connection budget" }}
{{- end }}
{{- end }}
{{- if or (gt (int .Values.iis.runtime.admission.minimum) (int .Values.iis.runtime.admission.initial)) (gt (int .Values.iis.runtime.admission.minimum) (int .Values.iis.connectionPool)) }}
{{- fail "IIS admission minimum must fit the initial target and pod SQL budget" }}
{{- end }}
{{- if or .Values.keda.crds.install (index .Values "external-secrets").installCRDs (index .Values "kube-prometheus-stack").crds.enabled (index .Values "dragonfly-operator").crds.install }}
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

{{/* Logical telemetry identities match the service inventory; group selectors use part-of instead. */}}
{{- define "outsystems.queuedApp" -}}
{{- ternary "collector" "api" (eq . "collector") -}}
{{- end -}}

{{/* Backing resources admit explicit images, bounded replicas and same-namespace credentials. */}}
{{- define "outsystems.validateBacking" -}}
{{- if and .Values.workloads.enabled .Values.backing.enabled }}
{{- if not .Values.queued.enabled }}{{- fail "Backing resources require queued services" }}{{- end }}
{{- range $name := list "kafka" "cache" }}
{{- $component := index $.Values.backing $name }}
{{- if and $component.enabled (not (regexMatch "@sha256:[a-f0-9]{64}$" $component.image)) }}
{{- fail "Each enabled backing service requires an immutable reviewed image digest" }}
{{- end }}
{{- end }}
{{- if and .Values.backing.kafka.enabled (lt (int .Values.backing.kafka.replicas) 3) }}
{{- fail "Kafka requires at least three combined quorum members" }}
{{- end }}
{{- if and .Values.backing.cache.enabled (lt (int .Values.backing.cache.replicas) 2) }}
{{- fail "The cache requires a primary and at least one asynchronous replica" }}
{{- end }}
{{- if and .Values.backing.kafka.enabled .Values.network.enabled (empty .Values.backing.controlPlaneEgress) }}
{{- fail "Kafka entity operators require explicit Kubernetes API egress" }}
{{- end }}
{{- if .Values.backing.cache.enabled }}
{{- $_ := required "The cache requires an existing password Secret" .Values.backing.cache.passwordSecret }}
{{- end }}
{{- end }}
{{- end -}}

{{/* Application identity has one owner; the optional load namespace follows explicit admission. */}}
{{- define "outsystems.applicationNamespaces" -}}
{{- $namespaces := list .Values.namespaces.iis .Values.namespaces.sql -}}
{{- if or .Values.namespaces.includeGenerator .Values.load.enabled -}}
{{- $namespaces = append $namespaces .Values.network.generatorNamespace -}}
{{- end -}}
{{- toYaml (uniq $namespaces) -}}
{{- end -}}
