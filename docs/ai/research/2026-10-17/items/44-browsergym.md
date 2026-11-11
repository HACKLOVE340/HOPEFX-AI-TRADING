# BrowserGym

**Inspection date:** 2026-10-17\
**Primary reference:** [ServiceNow/BrowserGym on GitHub](https://github.com/ServiceNow/BrowserGym)

## Relevance to HOPEFX AI Hub

BrowserGym is an open framework for running and evaluating web-browsing agents, packaged around Gymnasium environments and Playwright-controlled Chromium. It is relevant if HOPEFX AI Hub needs a research harness for agents that interact with browser-based trading or finance applications, or a reproducible way to test web-task agents. It is not a visual asset library, a graphics renderer, a market-data source, or a trading strategy engine. The project itself cautions that it is a research framework, not a consumer product, and says to use it with caution.[1]

## Interaction and verified rendering

The documented loop is `env = gym.make(...)`, `obs, info = env.reset()`, repeated `obs, reward, terminated, truncated, info = env.step(action)`, and `env.close()`. An agent supplies actions; BrowserGym executes them in the browser. The README shows an open-ended task with a start URL and user-message interaction, as well as task IDs for several benchmarks.[1] The core `BrowserEnv` source confirms a Gymnasium environment with a Unicode action space. Its default observation includes a screenshot (RGB `uint8` image), DOM representation, accessibility-tree object, element properties, focused element identifier, URL, open pages, chat and action status. It also supports raw page output.[2]

**Rendering classification:** this uses an actual web browser (Playwright Chromium) to render live webpages, with screenshot capture and structured DOM/accessibility-tree extraction. This is not static-image generation or rendering of articulated 2D/2.5D or rigged 3D characters/scenes. No such character/scene renderer was verified. It does not generate or edit graphics; its primary function is execution of browser actions in web tasks, with observations and benchmark/evaluation plumbing. The README shows a demo-agent workflow and links an example video, but no live hosted runnable demo was verified.[1][2]

## Evidence level

**Docs + source verified; no runtime execution performed.** The README demonstrates the API shape and install/benchmark workflow. Core environment implementation was inspected for observation and action spaces and Chromium/Playwright setup. The docs site did not yield extractable content during inspection, and the linked OpenReview paper required a verification challenge, so no claims here depend on those pages. No benchmark was installed or run in this inspection.[1][2][3]

## Recommendation: adapt for a narrow use

**Adapt, not adopt as a user-facing Hub feature.** Consider it as an optional isolated test harness for browser-agent evaluation, if browser automation is within scope. Its Gymnasium reset/step interface, screenshot/DOM/a11y observations, benchmark registrations, and trace/video options are useful research infrastructure. Do not treat it as an image/animation solution, a production trading agent, or as evidence that an agent is safe to use with real financial accounts. The project’s own caution and research focus argue for sandboxing and human review before any real-world browser actions.[1][2]

## Licence and attribution

The repository root `LICENSE` identifies the code as **Apache License, Version 2.0** and includes the standard notice that the software is provided “AS IS”; the core package metadata separately declares `Apache-2.0`.[2][4] The license text inspected states: “Copyright 2024 ServiceNow Licensed under the Apache License, Version 2.0” and directs users to <https://www.apache.org/licenses/LICENSE-2.0>. Preserve the applicable copyright/license notice and comply with Apache-2.0 redistribution conditions, including reproducing the license and any applicable NOTICE file and marking modified files. **Attribution:** “BrowserGym, ServiceNow, Apache License 2.0” is a concise project attribution; verify and preserve any upstream NOTICE and third-party benchmark/data terms before redistributing a bundle. Benchmark environments and external websites/data may have terms separate from BrowserGym’s core license; this inspection does not establish those separate rights.[1][2][4]

## Mobile, accessibility, and performance

The inspected configuration and setup focus on Chromium and configurable viewport dimensions; the README directs users to install Playwright Chromium. No verified native mobile-browser support or mobile-specific validation was found. A configurable viewport is not proof of mobile compatibility.[1][2] Accessibility-tree extraction is available as an agent observation; this is not evidence of WCAG conformance, accessible controls, or assistive-technology support in the framework’s own interface or benchmark sites. The core source includes a pre-observation delay and a Playwright timeout setting, but no performance benchmark or throughput guarantee was verified. Performance will depend on the target site, benchmark setup, browser, observation extraction, and agent/model loop.[1][2]

## Integration cost and limitations

Core setup requires Python (>3.9 per package metadata), installation of BrowserGym and Playwright Chromium; benchmarks can have additional setup steps. The README offers core-only and benchmark-specific packages. Integrating requires Python/Gymnasium conventions and browser-agent action/observation handling. Some benchmarks need additional environment configuration or services; setup requirements are benchmark-specific. BrowserGym is oriented to experiments, and its README explicitly warns it is not a consumer product. Account credentials, site side effects, prompt-injection/security risk, changing web interfaces, and benchmark-specific licensing require separate assessment. The research inspection did not validate compatibility with HOPEFX’s architecture or test a live task.[1][2]

## References

[1]: https://github.com/ServiceNow/BrowserGym "BrowserGym repository README"
[2]: https://raw.githubusercontent.com/ServiceNow/BrowserGym/main/browsergym/core/src/browsergym/core/env.py "BrowserGym core environment source"
[3]: https://browsergym.github.io/BrowserGym/ "BrowserGym documentation site"
[4]: https://raw.githubusercontent.com/ServiceNow/BrowserGym/main/LICENSE "BrowserGym repository license"
[5]: https://raw.githubusercontent.com/ServiceNow/BrowserGym/main/browsergym/core/pyproject.toml "BrowserGym core package metadata"
