# Component skill per symbol (2026-11-29)

Measured with `python scripts/measure_component_skill.py --symbol <SYM>` (one run per
symbol, Python 3.12, development rows only: every OOS bar is before the frozen test split
2024-07-10). Horizon 5 days, family of 11 strategies, family-corrected AUC lower bound
(Bonferroni over the family), weights by `ml.component_skill.skill_weight`.

**Result: 0 of 77 strategy-symbol pairs pass. Every weight is 0.** A no-skill result is
recorded as one; nothing was registered or promoted.

The ledger JSON files themselves (`ml/component_skill_ledger.<SYM>.json`) are **not
committed**: they carry sha256 source identities, and the detect-secrets hook excludes
only `ml/component_skill_ledger.json`. Until that exclude is widened, a missing per-symbol
ledger reads as weight 0 with a reason naming the symbol (`ml.component_skill.ledger_for`),
which is the same weight this measurement produced. Regenerate with the command above.

XAUUSD's committed ledger (`ml/component_skill_ledger.json`) was not re-measured or changed.

| Symbol | OOS window | n | Base rate up | Best AUC (strategy) | Its family-corrected low | Passed |
|---|---|---:|---:|---|---:|---:|
| AUDUSD | 2016-07-11 → 2024-07-02 | 2081 | 0.5046 | 0.513 (MeanReversionStrategy) | 0.4909 | 0 of 11 |
| BTCUSD | 2016-07-09 → 2024-07-04 | 2918 | 0.5446 | 0.5283 (EMAcrossoverStrategy) | 0.4854 | 0 of 11 |
| ETHUSD | 2017-01-01 → 2024-07-04 | 2742 | 0.5419 | 0.5264 (EMAcrossoverStrategy) | 0.4833 | 0 of 11 |
| EURUSD | 2016-07-11 → 2024-07-02 | 2081 | 0.4959 | 0.529 (StochasticStrategy) | 0.4922 | 0 of 11 |
| GBPUSD | 2016-07-11 → 2024-07-02 | 2081 | 0.4921 | 0.5335 (RSIStrategy) | 0.4955 | 0 of 11 |
| USDCHF | 2016-07-11 → 2024-07-02 | 2081 | 0.5022 | 0.5139 (StochasticStrategy) | 0.4789 | 0 of 11 |
| USDJPY | 2016-07-11 → 2024-07-02 | 2081 | 0.5627 | 0.5338 (BollingerBandsStrategy) | 0.487 | 0 of 11 |

Per-strategy metrics, all symbols:

| Symbol | Strategy | OOS acc | Majority | AUC | Corrected low | View rate |
|---|---|---:|---:|---:|---:|---:|
| AUDUSD | BollingerBandsStrategy | 0.4887 | 0.5046 | 0.5036 | 0.4615 | 0.4709 |
| AUDUSD | BreakoutStrategy | 0.4974 | 0.5046 | 0.4869 | 0.4522 | 0.3296 |
| AUDUSD | EMAcrossoverStrategy | 0.4916 | 0.5046 | 0.4883 | 0.4372 | 1.0 |
| AUDUSD | ITS8OSStrategy | 0.5046 | 0.5046 | 0.5 | 0.5 | 0.0 |
| AUDUSD | MACDStrategy | 0.4801 | 0.5046 | 0.4809 | 0.4318 | 1.0 |
| AUDUSD | MeanReversionStrategy | 0.5103 | 0.5046 | 0.513 | 0.4909 | 0.098 |
| AUDUSD | MovingAverageCrossover | 0.5046 | 0.5046 | 0.5 | 0.5 | 0.0 |
| AUDUSD | PullbackStrategy | 0.5046 | 0.5046 | 0.5 | 0.5 | 0.0 |
| AUDUSD | RSIStrategy | 0.506 | 0.5046 | 0.5082 | 0.472 | 0.2158 |
| AUDUSD | SMCICTStrategy | 0.5036 | 0.5046 | 0.4933 | 0.4818 | 0.025 |
| AUDUSD | StochasticStrategy | 0.5002 | 0.5046 | 0.506 | 0.4702 | 0.3445 |
| BTCUSD | BollingerBandsStrategy | 0.5127 | 0.5446 | 0.4802 | 0.4445 | 0.5727 |
| BTCUSD | BreakoutStrategy | 0.5353 | 0.5446 | 0.5085 | 0.4839 | 0.1864 |
| BTCUSD | EMAcrossoverStrategy | 0.5188 | 0.5446 | 0.5283 | 0.4854 | 1.0 |
| BTCUSD | ITS8OSStrategy | 0.5446 | 0.5446 | 0.5 | 0.5 | 0.0 |
| BTCUSD | MACDStrategy | 0.4952 | 0.5446 | 0.4816 | 0.443 | 1.0 |
| BTCUSD | MeanReversionStrategy | 0.526 | 0.5446 | 0.4896 | 0.4678 | 0.1199 |
| BTCUSD | MovingAverageCrossover | 0.5439 | 0.5446 | 0.4993 | 0.496 | 0.0041 |
| BTCUSD | PullbackStrategy | 0.5446 | 0.5446 | 0.4998 | 0.4961 | 0.0027 |
| BTCUSD | RSIStrategy | 0.4935 | 0.5446 | 0.4747 | 0.4392 | 0.3005 |
| BTCUSD | SMCICTStrategy | 0.5425 | 0.5446 | 0.4959 | 0.4905 | 0.0072 |
| BTCUSD | StochasticStrategy | 0.5093 | 0.5446 | 0.4762 | 0.4457 | 0.3386 |
| ETHUSD | BollingerBandsStrategy | 0.5055 | 0.5419 | 0.49 | 0.4495 | 0.5642 |
| ETHUSD | BreakoutStrategy | 0.5357 | 0.5419 | 0.5176 | 0.4924 | 0.1856 |
| ETHUSD | EMAcrossoverStrategy | 0.5168 | 0.5419 | 0.5264 | 0.4833 | 0.9909 |
| ETHUSD | ITS8OSStrategy | 0.5419 | 0.5419 | 0.5 | 0.5 | 0.0 |
| ETHUSD | MACDStrategy | 0.4989 | 0.5419 | 0.5011 | 0.4585 | 0.9876 |
| ETHUSD | MeanReversionStrategy | 0.5219 | 0.5419 | 0.488 | 0.4647 | 0.1251 |
| ETHUSD | MovingAverageCrossover | 0.5423 | 0.5419 | 0.4985 | 0.4935 | 0.0073 |
| ETHUSD | PullbackStrategy | 0.5419 | 0.5419 | 0.4986 | 0.4945 | 0.0033 |
| ETHUSD | RSIStrategy | 0.5015 | 0.5419 | 0.479 | 0.4406 | 0.2856 |
| ETHUSD | SMCICTStrategy | 0.5423 | 0.5419 | 0.4993 | 0.4948 | 0.0051 |
| ETHUSD | StochasticStrategy | 0.5139 | 0.5419 | 0.4865 | 0.4574 | 0.3249 |
| EURUSD | BollingerBandsStrategy | 0.4969 | 0.5041 | 0.5115 | 0.4686 | 0.4844 |
| EURUSD | BreakoutStrategy | 0.4839 | 0.5041 | 0.4718 | 0.4334 | 0.4003 |
| EURUSD | EMAcrossoverStrategy | 0.4801 | 0.5041 | 0.4828 | 0.4292 | 1.0 |
| EURUSD | ITS8OSStrategy | 0.4959 | 0.5041 | 0.5 | 0.5 | 0.0 |
| EURUSD | MACDStrategy | 0.4892 | 0.5041 | 0.4948 | 0.4486 | 1.0 |
| EURUSD | MeanReversionStrategy | 0.5017 | 0.5041 | 0.5089 | 0.4849 | 0.1024 |
| EURUSD | MovingAverageCrossover | 0.4959 | 0.5041 | 0.5 | 0.5 | 0.0 |
| EURUSD | PullbackStrategy | 0.4959 | 0.5041 | 0.5005 | 0.498 | 0.0014 |
| EURUSD | RSIStrategy | 0.5046 | 0.5041 | 0.5135 | 0.4783 | 0.2062 |
| EURUSD | SMCICTStrategy | 0.5017 | 0.5041 | 0.501 | 0.4859 | 0.0404 |
| EURUSD | StochasticStrategy | 0.506 | 0.5041 | 0.529 | 0.4922 | 0.3508 |
| GBPUSD | BollingerBandsStrategy | 0.4945 | 0.5079 | 0.518 | 0.4717 | 0.5012 |
| GBPUSD | BreakoutStrategy | 0.481 | 0.5079 | 0.482 | 0.4445 | 0.3445 |
| GBPUSD | EMAcrossoverStrategy | 0.5055 | 0.5079 | 0.5033 | 0.4512 | 1.0 |
| GBPUSD | ITS8OSStrategy | 0.4921 | 0.5079 | 0.5 | 0.5 | 0.0 |
| GBPUSD | MACDStrategy | 0.5113 | 0.5079 | 0.5181 | 0.4693 | 1.0 |
| GBPUSD | MeanReversionStrategy | 0.4911 | 0.5079 | 0.5033 | 0.4786 | 0.1091 |
| GBPUSD | MovingAverageCrossover | 0.4921 | 0.5079 | 0.5 | 0.5 | 0.0 |
| GBPUSD | PullbackStrategy | 0.4921 | 0.5079 | 0.4995 | 0.4977 | 0.0005 |
| GBPUSD | RSIStrategy | 0.5099 | 0.5079 | 0.5335 | 0.4955 | 0.2263 |
| GBPUSD | SMCICTStrategy | 0.494 | 0.5079 | 0.5005 | 0.4893 | 0.0264 |
| GBPUSD | StochasticStrategy | 0.4964 | 0.5079 | 0.5155 | 0.4763 | 0.3426 |
| USDCHF | BollingerBandsStrategy | 0.4969 | 0.5022 | 0.5117 | 0.4689 | 0.4959 |
| USDCHF | BreakoutStrategy | 0.4882 | 0.5022 | 0.4907 | 0.4525 | 0.3945 |
| USDCHF | EMAcrossoverStrategy | 0.4935 | 0.5022 | 0.4827 | 0.4339 | 1.0 |
| USDCHF | ITS8OSStrategy | 0.5022 | 0.5022 | 0.5 | 0.5 | 0.0 |
| USDCHF | MACDStrategy | 0.493 | 0.5022 | 0.4858 | 0.4384 | 1.0 |
| USDCHF | MeanReversionStrategy | 0.5002 | 0.5022 | 0.5059 | 0.4824 | 0.1033 |
| USDCHF | MovingAverageCrossover | 0.5022 | 0.5022 | 0.5 | 0.5 | 0.0 |
| USDCHF | PullbackStrategy | 0.5022 | 0.5022 | 0.4976 | 0.4919 | 0.0024 |
| USDCHF | RSIStrategy | 0.5094 | 0.5022 | 0.5128 | 0.473 | 0.2235 |
| USDCHF | SMCICTStrategy | 0.5031 | 0.5022 | 0.5057 | 0.489 | 0.05 |
| USDCHF | StochasticStrategy | 0.5123 | 0.5022 | 0.5139 | 0.4789 | 0.3508 |
| USDJPY | BollingerBandsStrategy | 0.5372 | 0.5627 | 0.5338 | 0.487 | 0.5065 |
| USDJPY | BreakoutStrategy | 0.543 | 0.5627 | 0.4849 | 0.4445 | 0.4065 |
| USDJPY | EMAcrossoverStrategy | 0.5147 | 0.5627 | 0.5075 | 0.4553 | 1.0 |
| USDJPY | ITS8OSStrategy | 0.5627 | 0.5627 | 0.5 | 0.5 | 0.0 |
| USDJPY | MACDStrategy | 0.4733 | 0.5627 | 0.4814 | 0.435 | 1.0 |
| USDJPY | MeanReversionStrategy | 0.5579 | 0.5627 | 0.5116 | 0.4885 | 0.1038 |
| USDJPY | MovingAverageCrossover | 0.5627 | 0.5627 | 0.5 | 0.5 | 0.0 |
| USDJPY | PullbackStrategy | 0.5627 | 0.5627 | 0.4999 | 0.4976 | 0.001 |
| USDJPY | RSIStrategy | 0.5473 | 0.5627 | 0.5124 | 0.4747 | 0.2359 |
| USDJPY | SMCICTStrategy | 0.5617 | 0.5627 | 0.5032 | 0.4897 | 0.0399 |
| USDJPY | StochasticStrategy | 0.5348 | 0.5627 | 0.4978 | 0.4609 | 0.3556 |
