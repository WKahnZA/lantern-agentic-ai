# Cost model

The [solution design](solution-design.md#8-cost) gives Lantern's costs: about €3,100 a month to run in production (an estimate of €3,129 at Azure list prices of 19 October 2026).

`infra/price-check.ps1` rebuilds the production estimate from the Azure Retail Prices API. The evaluation tools convert US dollar prices ([model-prices.md](model-prices.md)) to euros at this rate:

EUR 1 = USD 1.1350
