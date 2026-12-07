# `prefers-reduced-motion` — HOPEFX AI Hub research

- **ID:** 68
- **Reference:** [MDN: `prefers-reduced-motion`](https://developer.mozilla.org/en-US/docs/Web/CSS/%40media/prefers-reduced-motion)
- **Inspection date:** 2026-10-17
- **Capability:** CSS media feature that exposes the user's operating-system/browser preference for minimizing non-essential motion. `reduce` evaluates true when the preference is enabled; `no-preference` means no preference is known. The feature is a preference signal, not a renderer, animation authoring tool, generator, editor, or execution service.

## Relevance and behavior

Directly relevant as an accessibility guardrail for any HOPEFX AI Hub interface animation, including chart transitions, loading states, animated indicators, or decorative motion. The reference explains that interfaces can remove, reduce, or replace motion-based animations. It specifically warns that scaling and panning large objects can be vestibular triggers. Apply the signal to all motion-bearing interface layers rather than assuming that removing one CSS animation covers canvas, WebGL, video, or JavaScript-driven motion.

The documented interaction pattern is a CSS media query that overrides the normal animation rule. MDN's example has a continuously scaling `pulse` animation by default, then substitutes a slower `dissolve` animation when `reduce` matches. It also changes background color and adds overline text to make the state switch visible. Because the reduced-motion rule comes later and has equal specificity, it takes precedence. Example pattern:

```css
.animation {
  animation: pulse 1s linear infinite both;
}

@media (prefers-reduced-motion: reduce) {
  .animation {
    animation: dissolve 4s linear infinite both;
  }
}
```

For a financial dashboard, prefer stopping nonessential motion or replacing it with a static/state-change cue. Preserve information and status conveyed by animation through text, shape, or color changes that remain perceivable without movement. The example's alternate animation is illustrative, not a requirement that every reduced-motion state continue to animate.

## Rendering and asset classification

**Rendering method (verified):** browser CSS media-query evaluation and CSS animation/keyframe styling. The reference is a CSS API/documentation page with a code example, not a rendering engine or media-asset workflow. It does not document image generation, image editing, asset execution, or animation creation beyond CSS styling.

- **Static image:** not applicable; no image-generation capability evidenced.
- **Articulated 2D/2.5D:** not applicable as an asset or animation system. CSS can style web motion, but this source does not describe skeletal/articulated animation.
- **Rigged 3D:** not applicable; no 3D/rigging method evidenced.

## Evidence and verification

**Evidence level: documentation/code example.** The supplied MDN reference was opened and its text, behavior description, syntax, code example, warning, and “Baseline Widely available” statement were inspected. Its embedded demonstration is described as switching from scaling to dissolve when the system preference changes. A live runtime test or source-code inspection of the embedded demo was not performed; therefore the reported behavior is documented rather than independently runtime-verified. MDN reports support across many devices and browser versions since January 2020; no separate compatibility database was consulted, and this should not be read as a guarantee for every embedded webview or non-CSS rendering layer.

## Recommendation

**Adopt.** Use `@media (prefers-reduced-motion: reduce)` as the baseline opt-in signal for motion reduction in the Hub's web UI. It is a low-cost, platform-native way to honor an explicit user preference. Adapt the policy by reducing/stopping unnecessary movement, retaining essential state feedback, and ensuring any custom canvas/WebGL/JS animation checks the same preference. Do not copy the scaling demo's default behavior as a product design recommendation: MDN itself warns that scaling can be problematic.

## Mobile, accessibility, and performance

MDN lists reduced-motion preference controls for iOS and Android 9+, as well as desktop systems. That indicates the platform preference is intended to reach mobile browsers, but the page does not test particular mobile browsers, embedded webviews, or native apps. Verify it in HOPEFX's actual supported browser/webview matrix. Respecting this preference addresses a meaningful vestibular accessibility concern; do not require users to find a separate in-app setting as the only way to reduce motion. Provide a legible non-motion equivalent for animated status changes. The media query itself is a lightweight CSS condition; performance impact is negligible in normal use, while reducing continuous animation can avoid unnecessary repaint/compositing work and motion on constrained devices. That performance benefit is an engineering inference, not a measured result reported by the reference.

## Integration cost and limitations

**Cost: low for CSS UI, moderate for mixed renderers.** Add reduced-motion rules alongside existing CSS animations and transitions. Inventory JS timers, canvas/WebGL, animated SVG, video, and third-party charting components separately; this reference does not supply APIs or code for those systems. Ensure reduced rules cover transitions as well as keyframes where applicable, and test both preference states. Avoid globally disabling all transitions if that removes essential feedback. The media feature reports a preference; it does not prescribe a design, force an application to comply, or guarantee that every operating system/browser combination exposes the setting identically.

## Licence and attribution

The fetched MDN article text did not expose a page-specific copyright or licence statement in the extracted content. MDN documentation is generally published under **Creative Commons Attribution-ShareAlike 2.5 (CC BY-SA 2.5)**, subject to exceptions and page-specific notices; confirm the live MDN licensing footer before reproducing substantial article text or code in a distributed product. For this note, attribution is to MDN contributors and the linked article. No separate asset or demo code was copied into product code. The source excerpt in this record is a short functional illustration. **Do not treat this note as confirming a different licence for any third-party material embedded or linked from the page.**

## References

[1]: https://developer.mozilla.org/en-US/docs/Web/CSS/%40media/prefers-reduced-motion "MDN: prefers-reduced-motion"
