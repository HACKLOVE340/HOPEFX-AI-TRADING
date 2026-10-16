# HOPEFX dashboard — 50-product design research, 2026-10-16

Scope: public official documentation/product material reviewed across five parallel research tracks. Not signed-in UI testing, a complete visual audit of 50 interfaces, or evidence that any pattern is already implemented in HOPEFX. Recommendations below are design inferences. Licensing of a product is not a grant to copy its code or branding. DVC entry concerns current DVC plot/VS Code workflows, not a claim that legacy Studio is current. Retool entry is Classic Apps.

## Selected composition

One coherent dense workstation: chart-first center; linked instrument watchlist; optional market-depth lens; compact account strip; actionable bottom blotter; saved layout modes; contextual inspection. AI/risk assistant CLOSED by default, summoned on request or meaningful events, dismissible and returning focus. Essential execution risk controls remain available in the canonical flow. No permanent AI/risk sculpture panel. Optional depth visualization requires a real depth feed; hide or label absence without fabricating it.

## Evidence index

| # | Product | Documented pattern | Official source |
|---|---|---|---|
| 1 | TradingView | Saved chart layouts | [Source](https://www.tradingview.com/support/solutions/43000746975-tradingview-layouts-a-quick-guide/) |
| 2 | IBKR TWS Mosaic | Linked instrument context | [Source](https://www.interactivebrokers.com/campus/trading-lessons/tws-chart-layout/) |
| 3 | thinkorswim | Flexible chart grid | [Source](https://toslc.thinkorswim.com/center/howToTos/thinkManual/charts/Flexible-Grid) |
| 4 | SaxoTrader | Linked modular workspaces | [Source](https://www.help.saxo/hc/en-gb/articles/360032966071-Setting-up-your-workspace-in-SaxoTrader-for-desktop) |
| 5 | TradeStation | Contextual execution matrix | [Source](https://www.tradestation.com/video/creating-a-matrix-and-editing-symbols/) |
| 6 | NinjaTrader | Price ladder and orders | [Source](https://static.ninjatrader.com/support/helpGuides/nt8/price_ladder_display.htm) |
| 7 | Quantower | Grouped panels and templates | [Source](https://www.quantower.com/interface-features) |
| 8 | Bookmap | Optional liquidity heatmap | [Source](https://bookmap.com/knowledgebase/docs/KB-SettingUpAndOperating-HeatmapMainChart) |
| 9 | Trading Technologies TT | Task-specific workspace widgets | [Source](https://library.tradingtechnologies.com/trade/overview/workspace-windows/description-workspace-windows/workspace-windows-overview/) |
| 10 | Koyfin | Configurable watchlists | [Source](https://www.koyfin.com/help/mydashboards-myd/) |
| 11 | Grafana | Context-preserving data links | [Source](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/configure-data-links/) |
| 12 | Datadog | Compact configurable sections | [Source](https://docs.datadoghq.com/dashboards/configure/) |
| 13 | Elastic Kibana | Filters and drilldowns | [Source](https://www.elastic.co/docs/explore-analyze/dashboards) |
| 14 | New Relic | Facet-driven context | [Source](https://docs.newrelic.com/docs/query-your-data/explore-query-data/dashboards/filter-new-relic-one-dashboards-facets/) |
| 15 | Dynatrace | Scope variables and segmentation | [Source](https://docs.dynatrace.com/docs/analyze-explore-automate/dashboards-and-notebooks/dashboards-new) |
| 16 | Splunk Dashboard Studio | Selection-driven investigation | [Source](https://help.splunk.com/en/splunk-enterprise/create-dashboards-and-reports/dashboard-studio/10.0/make-dashboards-dynamic-and-interactive/interactions/linking-interactions) |
| 17 | PagerDuty | Actionable incident queue | [Source](https://support.pagerduty.com/main/docs/operations-console) |
| 18 | Sentry | Underlying issue inspection | [Source](https://docs.sentry.io/product/dashboards/) |
| 19 | CloudWatch | Linked time windows | [Source](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/link_graphs_dashboard.html) |
| 20 | Azure Monitor Workbooks | Conditional detail visibility | [Source](https://learn.microsoft.com/en-us/azure/azure-monitor/visualize/workbooks-interactive-reports) |
| 21 | Tableau | Selection filters related views | [Source](https://help.tableau.com/current/pro/desktop/en-us/actions_dashboards.htm) |
| 22 | Power BI | Overview snapshots drill to report | [Source](https://learn.microsoft.com/en-us/power-bi/explore-reports/end-user-tiles) |
| 23 | Looker | Collapsible filters and exploration | [Source](https://docs.cloud.google.com/looker/docs/viewing-dashboards) |
| 24 | Qlik Sense | Shared selections | [Source](https://www.qlik.com/us/products/qlik-visualizations-dashboards) |
| 25 | Apache Superset | Native filter bar | [Source](https://superset.apache.org/user-docs/using-superset/creating-your-first-dashboard/) |
| 26 | Metabase | Chart click behavior | [Source](https://www.metabase.com/docs/latest/dashboards/interactive) |
| 27 | Redash | Parameterized widgets | [Source](https://redash.io/help/user-guide/dashboards/dashboard-editing/) |
| 28 | Mode | Searchable visualization filters | [Source](https://mode.com/help/articles/viz-filters/) |
| 29 | Sigma | Explicitly targeted controls | [Source](https://help.sigmacomputing.com/docs/intro-to-control-elements) |
| 30 | ThoughtSpot | Scoped cross-filters | [Source](https://docs.thoughtspot.com/cloud/26.9.0.cl/liveboard-filters) |
| 31 | Linear | Transient keyboard preview | [Source](https://linear.app/docs/peek) |
| 32 | Jira | Configurable gadgets | [Source](https://support.atlassian.com/jira-software-cloud/docs/add-and-customize-gadgets/) |
| 33 | GitHub Projects | Table board roadmap views | [Source](https://docs.github.com/en/issues/planning-and-tracking-with-projects/customizing-views-in-your-project/changing-the-layout-of-a-view) |
| 34 | GitLab | Purpose-specific analytics | [Source](https://docs.gitlab.com/user/analytics/analytics_dashboards/) |
| 35 | Vercel | Request trace timelines | [Source](https://vercel.com/docs/tracing) |
| 36 | Netlify | Resource/request investigation | [Source](https://docs.netlify.com/manage/monitoring/observability/overview/) |
| 37 | Stripe | Financial hierarchy and tasks | [Source](https://support.stripe.com/questions/dashboard-home-page-charts-for-business-insights) |
| 38 | Shopify | Period comparisons | [Source](https://help.shopify.com/en/manual/reports-and-analytics/shopify-reports/overview-dashboard/using-the-overview-dashboard) |
| 39 | Retool Classic | Event-opened drawer | [Source](https://docs.retool.com/classic-apps/concepts/intro) |
| 40 | Appsmith | Table actions and detail modal | [Source](https://www.appsmith.com/blog/the-complete-table-widget-building-complex-tables-with-appsmith) |
| 41 | Weights & Biases | Synchronized inspection steps | [Source](https://docs.wandb.ai/models/app/features/panels/media) |
| 42 | MLflow | Run and artifact comparison | [Source](https://www.mlflow.org/docs/latest/tracking/) |
| 43 | Neptune | Selected-run dashboards | [Source](https://docs.neptune.ai/custom_dashboard) |
| 44 | Comet | Task-appropriate visual gallery | [Source](https://www.comet.com/docs/v2/guides/comet-ui/experiment-management/visualizations/overview/) |
| 45 | ClearML | Task comparison plots and tables | [Source](https://www.clear.ml/docs/latest/docs/webapp/webapp_exp_comparing/) |
| 46 | Arize Phoenix | Inspectable agent traces | [Source](https://arize.com/docs/phoenix/tracing) |
| 47 | Evidently | Evaluation monitoring panels | [Source](https://www.evidentlyai.com/evidently-oss) |
| 48 | DVC | Revision-linked experiment plots | [Source](https://doc.dvc.org/user-guide/experiment-management/visualizing-plots) |
| 49 | TensorBoard | Model graph and profiling | [Source](https://www.tensorflow.org/tensorboard) |
| 50 | Seldon Enterprise Platform | Feature drift investigation | [Source](https://docs.seldon.ai/seldon-enterprise-platform/demos/seldon-core-v2/drift-detection) |

## Prototype limits

Generated concept is a static design image with simulated data. It does not prove interactions, animation, price accuracy, risk health or trading edge. Build a read-only interactive prototype next, then follow repository approval, implementation and evidence gates. The owner's correction overrides the rejected first image.
