{{- define "ipa-store.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "ipa-store.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "ipa-store.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/name: {{ include "ipa-store.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "ipa-store.selectorLabels" -}}
app.kubernetes.io/name: {{ include "ipa-store.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{- define "ipa-store.backend.selectorLabels" -}}
{{ include "ipa-store.selectorLabels" . }}
app.kubernetes.io/component: backend
{{- end }}

{{- define "ipa-store.frontend.selectorLabels" -}}
{{ include "ipa-store.selectorLabels" . }}
app.kubernetes.io/component: frontend
{{- end }}

{{- define "ipa-store.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "ipa-store.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{- define "ipa-store.secretName" -}}
{{- default (printf "%s-secrets" (include "ipa-store.fullname" .)) .Values.secrets.existingSecret }}
{{- end }}

{{/* Validated public URL + derived host */}}
{{- define "ipa-store.baseUrl" -}}
{{- $u := required "baseUrl is required (e.g. https://ipa.example.com)" .Values.baseUrl | trimSuffix "/" }}
{{- if not (hasPrefix "https://" $u) }}
{{- fail "baseUrl must start with https:// (iOS OTA install and the profile service require valid TLS)" }}
{{- end }}
{{- $u }}
{{- end }}

{{- define "ipa-store.host" -}}
{{- (urlParse (include "ipa-store.baseUrl" .)).host }}
{{- end }}

{{- define "ipa-store.image" -}}
{{- printf "%s:%s" .image.repository (default .chart.AppVersion .image.tag) }}
{{- end }}

{{/*
Backend routes. Each entry: path, type (Prefix|Exact).
*/}}
{{- define "ipa-store.backendPaths" -}}
- {path: /api, type: Prefix}
- {path: /auth, type: Prefix}
- {path: /manifest, type: Prefix}
- {path: /ipas, type: Prefix}
- {path: /register/profile, type: Exact}
- {path: /register/udid, type: Exact}
- {path: /healthz, type: Exact}
{{- end }}
