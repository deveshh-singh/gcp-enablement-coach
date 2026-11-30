# 1. Gemini fetches links, not the server

**Status:** accepted

## Context

Visitors can paste a link. If the server fetched it, a crafted address could make the
server request something private: most dangerously Cloud Run's metadata server at
`169.254.169.254`, which hands out the service's own credentials. This is server-side
request forgery (SSRF). Blocking private addresses is famously easy to get wrong
(redirects, DNS rebinding, IPv6 forms, decimal IPs).

## Decision

The server never connects to a visitor's link. It asks Gemini to read the page with
the URL context tool, which fetches it on Google's side, outside this service's network.
`sources.check_link` still turns away obvious mistakes, but security doesn't depend on it.

## Consequences

- No SSRF path exists to defend.
- Some pages, especially ones built by scripts, come back empty or partial. The app
  reads twice, keeps the longest result, then asks Google Search for the page
  (`Coach.read_link`). Each try is counted against the budget.
- Pages behind a login can't be read. Visitors are told to paste the text instead.
