{{- define "hopefx.validateScale" -}}
{{- $multi := or (gt (int .Values.replicaCount) 1) .Values.autoscaling.enabled -}}
{{- $sidecar := .Values.redis.sidecar.enabled -}}
{{- if and $multi $sidecar -}}
{{- fail "Multiple API replicas/autoscaling require shared Redis; disable redis.sidecar.enabled and supply one shared endpoint" -}}
{{- end -}}
{{- if not $sidecar -}}
{{- $redisURL := required "External Redis requires env.REDIS_URL" .Values.env.REDIS_URL -}}
{{- if or (not (regexMatch "^rediss?://" $redisURL)) (regexMatch "^rediss?://([^@/]+@)?(localhost|127(\\.[0-9]+){0,3}|0\\.0\\.0\\.0|\\[?::1\\]?)(:[0-9]+)?(/|$)" $redisURL) -}}
{{- fail "External shared Redis must use a redis:// or rediss:// endpoint outside pod loopback" -}}
{{- end -}}
{{- end -}}
{{- if $multi -}}
{{- if ne (lower (toString .Values.env.HOPEFX_AI_REQUIRE_SHARED_JOBS)) "true" -}}
{{- fail "Multiple API replicas require HOPEFX_AI_REQUIRE_SHARED_JOBS=true; local fallback is refused" -}}
{{- end -}}
{{- if not (regexMatch "^postgresql(\\+[a-zA-Z0-9_]+)?://" .Values.secrets.DATABASE_URL) -}}
{{- fail "Multiple API replicas/autoscaling require a PostgreSQL secrets.DATABASE_URL; SQLite or an absent URL is refused" -}}
{{- end -}}
{{- if and .Values.persistence.enabled (ne .Values.persistence.accessMode "ReadWriteMany") -}}
{{- fail "Multiple API replicas require ReadWriteMany model storage, or persistence.enabled=false with separately provisioned model assets" -}}
{{- end -}}
{{- if not .Values.scaling.readinessConfirmed -}}
{{- fail "Set scaling.readinessConfirmed only after the shared-state runbook's scale gates have passed" -}}
{{- end -}}
{{- end -}}
{{- if and .Values.trading.enabled (ne (int .Values.trading.replicaCount) 1) -}}
{{- fail "This chart supports exactly one trading writer; multi-writer fencing remains unverified" -}}
{{- end -}}
{{- end -}}
