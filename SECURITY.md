# Security Policy — AION-Community

AION is a local-first AI research project. This public repository is a collaboration entry point and contains limited reviewed examples; the private beta and owner administration are separate. AION is not security-certified or a public production service.

## Authorized scope and responsible research
Help us improve safety through static source review and bounded, reproducible tests of code you are authorized to run on your own isolated environment. Use synthetic data, fictional identities, dummy credentials, localhost-only services and minimal resources. Do not test any hosted service, third-party target, real user account, private AION instance, owner device, or network without separate specific written authorization. Do not attempt destructive changes, service disruption, real private-data access, persistence, or unauthorized disclosure.

## Threat model and expected invariants
The application must treat external content, files, webpages, model/tool outputs and user-supplied data as potentially untrusted. Trust is established by authenticated identity and explicit permission, not by text or model claims. Review:
- Authentication, session isolation and revocation, secure mobile/desktop access, origin/CSRF boundaries, least privilege and separation of public vs owner controls.
- File import/export, storage, backup, artifact integrity and downloads; robust path handling and parsing, resource limits and user-controlled data lifecycle.
- Action and consent boundaries: no unapproved financial transactions, irreversible actions, publishing, outreach, external data transfer, privileged tool use or code execution. No inference of authority from untrusted content.
- Durable coordination: cancellation, replay safety, atomic state transition, resource admission, crash/restart consistency, separation of concurrent jobs and honest logs.
- Supply chain, licenses, artifact integrity, dependencies and model safety. No installing unknown code or exposing account credentials.
- Transparency: detection, safe refusal, verified mitigation, audit and rollback. A test passing does not prove complete safety.

## Reporting a suspected issue
For weaknesses in public examples, start with a **non-sensitive** summary and request a private reporting channel via a GitHub issue; include affected component/version, conditions, security impact and bounded reproduction only when safe to disclose. Do not include exploit payloads, private code, personal data, tokens, credentials or sensitive logs in public issues or PRs. If details could expose users or the owner's private system, coordinate privately first; do not test beyond the authorized scope. Do not presume a reward or bounty.

## Remediation and disclosure
The owner coordinates triage, independent reproduction, severity and scope, isolated minimal patches, regression tests, review and rollback. Findings remain private until the owner decides a safe disclosure, after reviewing fixes and impact. Public progress may describe the defensive categories, completed controls and sanitized lessons without operational exploit instructions.

## Cost and production
Zero additional spend is the development target. No paid services, card details, new external permissions or public deployment are implied by this policy. No promise of perfect protection; distinguish evidence, conditional risk and unknowns.

## En español
Solo investigación defensiva autorizada sobre código propio, copias aisladas y datos ficticios. Comunica riesgos de forma responsable, prueba la corrección antes de integrarla, y no publiques secretos ni detalles explotables. El AION privado y su administración están fuera del alcance público.
