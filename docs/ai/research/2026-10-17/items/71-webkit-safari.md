# 71 — WebKit Safari Web API support status

**Inspection date:** 2026-10-17\
**Reference:** [WebKit Feature Status](https://webkit.org/status/)

## Finding and relevance

The referenced WebKit Feature Status page is explicitly retired. It contains no active Web API feature inventory, browser-version matrix, API examples, demonstrations, or implementation source. The page directs people seeking updated support data to MDN or Can I Use, and sends people seeking WebKit positions on emerging standards to WebKit Standards Positions. Therefore it is relevant as a pointer about where WebKit no longer publishes support information, but it cannot establish Safari support for any named API. Do not treat it as a feature catalogue or infer support/absence from the retired page. [1]

For this item, the product capability is **browser-platform compatibility reference**, not a user-facing animation or media capability. Its relevance to HOPEFX AI Hub is indirect: if the Hub relies on Safari Web APIs, feature-specific compatibility must be checked in an up-to-date compatibility source and, for consequential behavior, tested on supported Safari/iOS versions.

## Rendering and media categories

This page does not render generated media or expose a rendering API. It is documentation only. No static image production, articulated 2D/2.5D, rigged 3D, generation, editing, or execution capability is represented or verified here. The retired status page itself has ordinary document text; that is not evidence about Safari's rendering techniques or GPU/API support.

## Evidence and verification

**Evidence level: documentation (primary source), no feature-level source/runtime evidence.** The page was fetched and inspected directly. Its entire substantive statement is that the page has been retired, followed by links to alternative support data and standards positions. No API or demo is available to inspect, and no runtime test is applicable to the retired index. [1] MDN's compatibility-table guidance describes its compatibility information as browser compatibility data (BCD), backed by the browser-compat-data repository and available programmatically; it is a recommended next lookup, not evidence that any particular API works in Safari. [2]

The WebKit blog also presents a current sequence of Safari/WebKit release notes and feature articles. Those release-specific primary sources can be consulted once an API or Safari release is in scope, but do not replace an API-by-API compatibility check. [3]

## Recommendation

**Reject adopting this page as a support-data source; adapt the workflow by following its own referrals.** For API-specific checks, consult MDN BCD or Can I Use as an initial compatibility reference, then validate critical APIs against the applicable Safari release notes/specification and actual target-device runtime. For standards-position questions, use WebKit Standards Positions. The recommendation is about this retired reference only, not a rejection of Safari APIs generally.

## Licence and attribution

The inspected status page provides no explicit licence or reuse/attribution terms in its fetched page content. Consequently, no exact licence can be verified for this page; do not claim one or assume that the open-source licensing of WebKit software applies to this page's prose or design. Attribute factual use as “WebKit Feature Status (retired), https://webkit.org/status/” and link to the source. MDN's page is separately identified as CC BY-SA 2.5 on the MDN site, but that licence does not apply to WebKit's page. [1] [2]

## Mobile, accessibility, performance, integration

The reference does not document mobile-device support, accessibility behavior, or performance characteristics of individual APIs. It is a lightweight text page, but that observation does not establish any API runtime performance. No interactive API demo or source code exists on this page, so these implementation qualities are **unverified/not applicable at this index level**.

Integration cost of using the page itself is effectively none, but it cannot support a compatibility decision. The practical integration cost lies in selecting a specific API, identifying minimum Safari/iOS versions, checking permission/user-activation and secure-context requirements where relevant, designing a fallback, and testing on target devices. Those requirements cannot be itemized until the APIs and target versions are named. Safari/WebKit release-specific details may change; avoid hard-coding a general compatibility assertion from this retired page.

## References

[1]: https://webkit.org/status/ "WebKit Feature Status, retired"\
[2]: https://developer.mozilla.org/en-US/docs/MDN/Writing_guidelines/Page_structures/Compatibility_tables "MDN compatibility tables and Browser Compatibility Data"\
[3]: https://webkit.org/blog/ "WebKit blog and Safari release feature articles"
