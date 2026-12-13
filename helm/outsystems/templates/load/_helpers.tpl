{{/* Hash the complete explicit study coordinate so truncation preserves point uniqueness. */}}
{{- define "outsystems.loadName" -}}
{{- printf "load-%s-%s" (.Values.load.studyId | trunc 24 | trimSuffix "-") (.Values.load | toJson | sha256sum | trunc 16) -}}
{{- end -}}
