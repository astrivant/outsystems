{{/*
Require explicit target and replacement admission before either restore resource is rendered.
Input: the chart root with its merged Values. Output: empty text; missing admission aborts rendering.
*/}}
{{- define "outsystems.restore.validate" -}}

{{- if or (not .Values.restore.replaceExisting) (not .Values.restore.writesQuiesced) (ne .Values.restore.confirmDatabase .Values.database.name) }}
{{- fail "Restore requires exact database confirmation, replaceExisting=true and writesQuiesced=true" }}
{{- end }}
{{- $_ := required "restore.manifest requires an immutable selected checkpoint" .Values.restore.manifest }}
{{- $_ := required "image requires an immutable worker image" .Values.image }}
{{- $_ := required "storage.bucket requires the private archive bucket" .Values.storage.bucket }}
{{- $_ := required "serviceAccount.gcpEmail requires the Terraform restore identity" .Values.serviceAccount.gcpEmail }}
{{- end -}}
