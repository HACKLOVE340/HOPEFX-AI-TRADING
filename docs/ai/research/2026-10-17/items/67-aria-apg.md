# 67 — WAI-ARIA Authoring Practices Guide (APG)

**Inspection date:** 2026-10-17\
**Reference:** [WAI-ARIA Authoring Practices Guide](https://www.w3.org/WAI/ARIA/apg/)\
**Classification:** Accessibility authoring guidance and reusable interaction-pattern examples; not a visual-asset, animation, model-generation, or trading-data product.

## Relevance to HOPEFX AI Hub

The APG is relevant to the Hub wherever a web UI includes interactive controls: navigation menus, tabs, expandable sections, comboboxes, dialogs, sliders, alerts, tables, toolbars, and other widgets. Its purpose is to explain how to apply ARIA semantics, roles, states and properties, and keyboard support to common patterns. Patterns are accompanied by functional examples. It can inform accessible implementation and QA acceptance criteria, but is not a component framework, design system, chart library, or trading-specific compliance guarantee. [1] [2]

## Pattern and verified implementation

The representative pattern examined was **Modal Dialog**. APG specifies that a modal makes the rest of the page inert; focus moves into it, stays within its tabbable sequence on Tab and Shift+Tab, Escape closes it, and focus normally returns to the invoking control. It recommends a visible close control and an accessible name via `aria-labelledby` or `aria-label`. Set `aria-modal="true"` only if application behavior actually prevents outside interaction and the visual presentation obscures the outside content. [3]

The linked official demo is an HTML/CSS/JavaScript example with multiple dialogs, including a long-content dialog; its accessibility explanation documents different initial-focus strategies, focus restoration, and optional `aria-describedby`. The example says explicitly it is illustrative and **not intended for production without adaptation and assistive-technology testing**, particularly because support gaps may occur in mobile/touch browser and AT combinations. [4] The official repository source was inspected: HTML uses `role="dialog"`, `aria-labelledby`, `aria-modal`, and selected `aria-describedby` references; the example's JS manages opening/closing and focus behavior; CSS implements a fixed backdrop and hides body scrolling while the dialog is open. This is web DOM rendering and interaction, not an image or 2D/3D scene renderer. [5] [6]

The example's responsive note says the dialog fills the screen on small displays, and describes covering the background to avoid background movement while scrolling dialog content. This is example-specific, not a universal APG requirement. [4]

## Rendering, generation, editing, execution

- **Static image:** none. The APG does not supply a relevant static visual asset for this use.
- **Articulated 2D/2.5D:** none. No character, skeletal animation, or scene composition capability was verified.
- **Rigged 3D:** none. No 3D model or rigging capability was verified.
- **Rendering method verified:** DOM-based HTML with CSS presentation and JavaScript behavior for the modal example. This concerns interactive interface rendering, not visual FX rendering. [5] [6]
- **Generation/editing:** no AI or automated generation/editing capability is offered. The APG is guidance and example code.
- **Execution:** browser execution of its functional example is documented and a live example is linked. We inspected the demo documentation and source, not an automated cross-browser runtime test. No runtime performance benchmark or compatibility matrix result was verified here. [4] [5]

## Evidence level

**Docs + source.** Official APG pattern documentation and official live example page were read. Official GitHub repository source was cloned and inspected for the dialog HTML, JavaScript, CSS and repository license statement. The published example page identifies a functional demo, but this inspection did not run or independently test it with browsers or assistive technologies. Claims about the implementation's exact runtime behavior are therefore documentation/source evidence, not independent runtime verification. [3] [4] [5] [6]

## Recommendation: adopt principles, adapt examples, reject as FX/rendering tool

**Adopt** the semantic-first and keyboard interaction guidance as design and QA requirements for relevant Hub controls. Prefer native HTML semantics where appropriate; implement complete keyboard and focus behavior, accessible names/descriptions, and truthful modal state. [1] [3]

**Adapt** the example code only after evaluating the actual component architecture, browser/assistive-technology support, responsive needs, and test coverage. Follow the example's own warning: do not treat demo code as production-ready or copy it without validation. Test keyboard-only use, focus visibility/restoration, screen readers, touch/mobile behavior, zoom/reflow, and nested dialogs if applicable. [4]

**Reject** it as a static-image, 2D/2.5D animation, rigged 3D, chart-rendering, or AI generation/editing solution: those capabilities are outside the reference's stated purpose and were not found in inspected materials. The APG can complement those UI surfaces by making their surrounding controls accessible, but does not make canvas/WebGL content accessible automatically.

## Licence and attribution

The official repository states that documents in the repository are licensed under the **W3C Software and Document License**. The APG code examples are code components and the W3C document license says such clearly marked code examples are licensed under the W3C Software License. [7] [8]

For copied/modified code, the W3C Software License permits copying, modification and distribution with no fee, provided each copy/portion (including modifications) includes the full license NOTICE in a location viewable to users, preserves any pre-existing IP notices/disclaimers/terms, and includes a change notice such as: **“This software or document includes material copied from or derived from [title and URI of the W3C document]. Copyright © 2023 World Wide Web Consortium. https://www.w3.org/copyright/software-license-2023/”** Use the applicable original APG example title and URL in the notice. The exact notice must also be retained. [8]

For reproduced prose/document portions, the W3C Document License requires the source URL, the pre-existing copyright notice (or its prescribed W3C notice when absent), and document status if present on copies. It permits derivative works for implementation software/supporting materials/documentation only under stated notice conditions, and prohibits derivative works published as technical specifications. Authorship attribution is requested. Do not use W3C names or marks in advertising without written permission. [7] The sources checked do not establish a separate per-file license or third-party asset license for every image in the example; check assets individually before reusing them.

## Mobile, accessibility, and performance

The APG is directly valuable for accessibility: names, roles, states, keyboard operation, focus management, and interaction patterns are its core subject. But its examples are illustrative, may have support gaps, and require evaluation with actual assistive technologies. In particular, a misleading `aria-modal="true"` can make outside content inaccessible to AT users even if other users can still interact with it. [3] [4]

Mobile guidance is pattern/example-specific rather than a comprehensive mobile framework. The dialog demo describes full-screen small-screen treatment and mitigating background motion, but explicitly cautions about mobile/touch support gaps. [4] Performance is not measured or guaranteed by APG. The simple semantic/DOM example implies no external rendering engine, but no bundle-size, throughput, or latency measurements were verified. Avoid claiming a performance benefit without project-specific measurement.

## Integration cost and limitations

**Cost: low-to-moderate for consultation; moderate per custom widget implementation and verification.** The guide itself can be used without a runtime dependency. Implementing patterns requires engineering for semantics, state, keyboard behavior, focus lifecycle, responsive presentation, and tests; complexity rises for composite widgets, nested dialogs, and bespoke controls. APG does not provide a turnkey maintained component package, visual styling system, product-specific requirements, or assurance that an implementation works across a target browser/AT matrix. Use native HTML where it provides the needed behavior and test the resulting product. The example warns against direct production use. [1] [4]

## References

[1]: https://www.w3.org/WAI/ARIA/apg/ "WAI-ARIA Authoring Practices Guide home"
[2]: https://www.w3.org/WAI/ARIA/apg/patterns/ "APG patterns catalog"
[3]: https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/ "APG Modal Dialog Pattern"
[4]: https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/examples/dialog/ "APG Modal Dialog Example"
[5]: https://github.com/w3c/aria-practices/tree/main/content/patterns/dialog-modal/examples "Official APG modal dialog example source"
[6]: https://github.com/w3c/aria-practices/blob/main/content/patterns/dialog-modal/examples/js/dialog.js "APG modal dialog example JavaScript"
[7]: https://www.w3.org/copyright/document-license-2023/ "W3C Document License 2023"
[8]: https://www.w3.org/copyright/software-license-2023/ "W3C Software and Document License 2023"
