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
