
## Deployment status

`AI_JOB_RUNNER_URL` and `AI_JOB_RUNNER_SECRET` are declared in `.env.example`, the primary Compose app service, and the Hostinger Compose app service. They intentionally default to empty. Until a real private runner deployment exists and values are injected into the server-side environment, the bridge returns `503` and the existing app is unaffected. No temporary sandbox URL or secret has been placed in source control.
