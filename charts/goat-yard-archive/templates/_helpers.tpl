{{/*
Expand the name of the chart.
*/}}
{{- define "goat-yard-archive.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "goat-yard-archive.fullname" -}}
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

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "goat-yard-archive.chart" -}}
{{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "goat-yard-archive.labels" -}}
helm.sh/chart: {{ include "goat-yard-archive.chart" . }}
{{ include "goat-yard-archive.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "goat-yard-archive.selectorLabels" -}}
app.kubernetes.io/name: {{ include "goat-yard-archive.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Image reference for a first-party image.

Takes an `image` map. Emits `repository@<digest>` when `.digest` is set, and
`repository:<tag>` otherwise.

Why this exists: a tag can be re-pointed at a different artefact after the fact,
so a tag does not identify what was tested. A digest does. Anything that has been
smoked is deployed by digest; the tag path stays for the ordinary case.

Fails loudly rather than rendering a malformed image reference. `digest` wins over
`tag` when both are set, so a pin cannot be silently defeated by a leftover tag.
*/}}
{{- define "goat-yard-archive.image" -}}
{{- $repo := .repository | default "" -}}
{{- if not $repo -}}
{{- fail "image.repository is required" -}}
{{- end -}}
{{- $digest := .digest | default "" -}}
{{- if $digest -}}
{{- if not (hasPrefix "sha256:" $digest) -}}
{{- fail (printf "image.digest must be a full digest starting with \"sha256:\" (got %q)" $digest) -}}
{{- end -}}
{{- printf "%s@%s" $repo $digest -}}
{{- else -}}
{{- $tag := .tag | default "" -}}
{{- if not $tag -}}
{{- fail "image.tag is required when image.digest is not set" -}}
{{- end -}}
{{- printf "%s:%s" $repo $tag -}}
{{- end -}}
{{- end }}


{{/*
Placement for a public-facing Deployment: api, ui, cloudflared.
Call: include "goat-yard-archive.publicPlacement" (dict "root" $ "c" .Values.api "name" "api")
Renders, in this order and each only when it has content:
  affinity      with replicaCount > 1: copies never share a node, and one copy
                runs in each power group (node label power-group=a|b, ruling
                20261220h). Both terms are required, not preferred: a copy that
                cannot be placed stays Pending and the others keep serving. The
                hostname term is kept because a node without the power-group
                label is not separated by the power-group term.
  nodeSelector  the component's own (or the chart-wide one), plus network=dmz
                only when dmz.enabled (RULING_20261220k: off until a DMZ exists).
  tolerations   the same, for the dmz taint.
*/}}
{{/*
One copy's share of a site-wide daily search total, as a slowapi limit string.
The limiter counts per process, so N copies each allowing the total would allow
N times the total. Rounded down: the copies together never exceed the total.
Fails the render rather than give a copy 0, which would refuse every search.
Usage: include "goat-yard-archive.perCopyDailyLimit" (dict "total" X "copies" N "name" "anonymous")
*/}}
{{- define "goat-yard-archive.perCopyDailyLimit" -}}
{{- $total := int .total -}}
{{- $copies := int .copies -}}
{{- if lt $copies 1 -}}
{{- fail (printf "api.replicaCount is %d; the daily limits need at least one copy" $copies) -}}
{{- end -}}
{{- $share := div $total $copies -}}
{{- if lt $share 1 -}}
{{- fail (printf "api.dailyLimits.%s (%d) is smaller than api.replicaCount (%d): a copy would allow 0 searches a day" .name $total $copies) -}}
{{- end -}}
{{- printf "%d/day" $share -}}
{{- end -}}

{{- define "goat-yard-archive.publicPlacement" -}}
{{- $root := .root -}}
{{- $c := .c -}}
{{- $sel := dict -}}
{{- with ($c.nodeSelector | default $root.Values.nodeSelector) }}{{- $sel = merge $sel . -}}{{- end }}
{{- if $root.Values.dmz.enabled }}{{- $sel = merge $sel $root.Values.dmz.nodeSelector -}}{{- end }}
{{- $tol := list -}}
{{- with ($c.tolerations | default $root.Values.tolerations) }}{{- $tol = concat $tol . -}}{{- end }}
{{- if $root.Values.dmz.enabled }}{{- $tol = concat $tol $root.Values.dmz.tolerations -}}{{- end }}
{{- if gt (int $c.replicaCount) 1 }}
affinity:
  podAntiAffinity:
    requiredDuringSchedulingIgnoredDuringExecution:
      - labelSelector:
          matchLabels:
            app.kubernetes.io/name: {{ include "goat-yard-archive.name" $root }}-{{ .name }}
            app.kubernetes.io/instance: {{ $root.Release.Name }}
        topologyKey: kubernetes.io/hostname
      - labelSelector:
          matchLabels:
            app.kubernetes.io/name: {{ include "goat-yard-archive.name" $root }}-{{ .name }}
            app.kubernetes.io/instance: {{ $root.Release.Name }}
        topologyKey: power-group
{{- end }}
{{- with $sel }}
nodeSelector:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with $tol }}
tolerations:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{/*
Rollout and drain shape for a Deployment with more than one copy.
"strategy": replace one copy at a time, removing the old one first. With one
copy required in each of two power groups there is no free group for a surge
pod, so the default (start a new pod first) would leave the rollout stuck.
*/}}
{{- define "goat-yard-archive.oneAtATime" -}}
{{- if gt (int .replicaCount) 1 }}
strategy:
  type: RollingUpdate
  rollingUpdate:
    maxSurge: 0
    maxUnavailable: 1
{{- end }}
{{- end -}}

{{/*
PodDisruptionBudget keeping one copy up through a voluntary drain. Rendered
only with two or more copies: with one, minAvailable 1 would block every drain.
Call: include "goat-yard-archive.publicPdb" (dict "root" $ "c" .Values.api "name" "api")
*/}}
{{- define "goat-yard-archive.publicPdb" -}}
{{- if gt (int .c.replicaCount) 1 }}
---
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: {{ include "goat-yard-archive.fullname" .root }}-{{ .name }}
  labels:
    app.kubernetes.io/name: {{ include "goat-yard-archive.name" .root }}-{{ .name }}
    app.kubernetes.io/instance: {{ .root.Release.Name }}
spec:
  minAvailable: 1
  selector:
    matchLabels:
      app.kubernetes.io/name: {{ include "goat-yard-archive.name" .root }}-{{ .name }}
      app.kubernetes.io/instance: {{ .root.Release.Name }}
{{- end }}
{{- end -}}
