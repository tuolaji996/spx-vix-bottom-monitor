# SPX Bottom Detection & Risk Monitoring System
### SPX + VIX + VIX3M + VVIX + DXY
Version: November 27, 2026

## 1. Objective and Monitoring Schedule

Automatically monitor the S&P 500 Index (SPX) for potential market bottoms, conditional accumulation opportunities, and strategy invalidation warnings.

- Time zone: America/Toronto (Eastern Time).
- Intraday monitoring: Every hour from 10:00 AM to 4:00 PM on US equity trading days.
- End-of-day verification: 5:00 PM using reliable official closing data.
- Skip US equity market holidays.
- Alerts represent observations made during scheduled scans, not real-time tick-by-tick notifications.

## 2. Data Sources and Validation

Use Yahoo Finance as the primary data source:

| Indicator | Symbol |
|---|---|
| S&P 500 Index | ^GSPC |
| Cboe Volatility Index | ^VIX |
| Cboe 3-Month Volatility Index | ^VIX3M |
| Cboe VIX Volatility Index | ^VVIX |
| US Dollar Index | DX-Y.NYB |

Cross-check against official Cboe, ICE, or other reliable sources when necessary.

For all market data, report:

- Actual data date.
- Quote timestamp in Eastern Time.
- Known data delays.
- Whether the data represents an intraday observation or an official closing value.

Do not treat quotes with different timestamps as strictly synchronized. Explicitly disclose missing, delayed, conflicting, or unverifiable data. Never fabricate market prices.

## 3. VIX Term Structure Monitoring

Calculate:

**R = VIX / VIX3M**

**Spread = VIX − VIX3M**

Interpret the term structure as follows:

- R > 1: Inverted volatility term structure.
- R = 1: Flat term structure.
- R < 1: Normal volatility term structure.

Count consecutive completed trading days with closing R > 1.

An inversion is officially resolved only when the closing ratio transitions from above 1 to 1 or below.

An intraday resolution must not be treated as a confirmed closing resolution.

### Inversion Duration

| Duration | Interpretation |
|---|---|
| 1–3 trading days | Rapid resolution; remain cautious about a secondary bottom |
| 4–10 trading days | Priority window for potential bottom detection |
| More than 10 trading days | Persistent market stress |

### Preliminary Historical Backtest

Previous exploratory 10-year backtesting produced the following results:

- Inversion resolution after 4–10 trading days: 6 successful observations out of 9, or 66.7%.
- Adding a same-day VVIX decline filter: 6 successful observations out of 8, or 75.0%.

These results are based on extremely small samples. They must not be interpreted as statistically robust probabilities or guaranteed future performance.

## 4. VVIX Confirmation Framework

Monitor VVIX as an additional measure of volatility uncertainty and market stress.

Compare:

- Current VVIX level.
- Previous trading day's closing level.
- Trend over the most recent three trading days.
- Whether VVIX remains relatively elevated.

### Positive Confirmation

Strengthen the potential bottom signal when:

- The VIX term structure resolves its inversion.
- VVIX declines.
- SPX demonstrates verifiable stabilization.

### Negative Confirmation

Reduce confidence when:

- VVIX rises while SPX rebounds.
- VVIX remains elevated despite declining VIX.
- SPX establishes a new low.
- Relevant market data cannot be reliably verified.

Do not interpret a decline in VIX alone as proof that the market has bottomed.

## 5. DXY US Dollar Index Monitoring

Primary source:

https://ca.finance.yahoo.com/quote/DX-Y.NYB/

Cross-check against ICE or other reliable sources when necessary.

During each scan, record:

- Latest DXY level.
- Actual quote date and Eastern Time timestamp.
- Known data delays.
- Percentage change from the previous close.
- Three-trading-day trend.
- Five-trading-day trend.

During end-of-day verification, disclose any timing differences between DXY and US equity market closing values.

### Risk Deterioration

Strengthen the risk assessment when the following conditions occur together:

- DXY strengthens.
- VIX/VIX3M inversion deteriorates.
- VVIX rises.
- SPX weakens.

### Potential Bottom Confirmation

Increase confidence in a potential bottom when:

- DXY weakens.
- The VIX term structure inversion resolves.
- VVIX declines.
- SPX demonstrates stabilization.

### Cross-Market Divergence

When DXY diverges from equity markets or volatility indicators, explicitly explain the divergence and avoid relying excessively on any individual indicator.

DXY is a supplementary macroeconomic confirmation indicator, not an independent trading trigger.

Do not:

- Assume a permanently negative correlation between DXY and equities.
- Issue a buy or sell signal based solely on DXY.
- Declare the end of a bear market solely because DXY declines.
- Override existing risk controls based on DXY movements.

Only issue a DXY-related alert when its movement is significant enough to materially change the overall risk or bottom assessment.

Include DXY data and its interpretation in every meaningful alert.

## 6. Risk Event Triggers

Generate an alert when any meaningful new event occurs:

1. The VIX/VIX3M ratio increases by at least 0.02 compared with the previous reliable observation.
2. The ratio crosses above 1.05, 1.10, or 1.20.
3. VVIX increases by at least 10% in a single trading day while the term structure is inverted or close to inversion.
4. An intraday inversion resolves.
5. The term structure becomes inverted again.
6. An inversion officially resolves at the close.
7. Consecutive inversion duration reaches the fourth or eleventh trading day.
8. SPX breaks below a relevant recent low.
9. The overall market bottom classification changes materially.
10. A significant DXY movement materially changes the combined risk assessment.

Avoid duplicate notifications for previously reported events.

If no meaningful new development occurs, remain silent.

## 7. Conditional SPX Accumulation Framework

Initial reference: SPX closed at approximately 7,549.94 on November 9, 2026.

The following price ranges are observation zones, not guaranteed support levels.

### Scenario A — First Accumulation Opportunity

Observation zone: SPX 7,480–7,500.

Issue a **Potential First-Stage Small Accumulation Opportunity** alert only when:

- SPX enters the observation zone.
- Verifiable stabilization or evidence of selling exhaustion emerges.
- VVIX does not rise significantly against the stabilization signal.
- The VIX/VIX3M ratio does not materially deteriorate.

Merely reaching the price zone is insufficient to generate a buy signal.

### Scenario B — Second Accumulation Opportunity

Observation zone: SPX 7,350–7,400.

Previous reference low: approximately 7,350.35.

Issue a **Potential Second-Stage Accumulation Opportunity** alert only when:

- SPX enters the observation zone.
- The relevant low holds.
- Verifiable stabilization emerges.
- VVIX and the VIX term structure demonstrate concurrent stabilization.

Do not automatically assume that a lower price represents better value or lower risk.

### Scenario C — Strategy Invalidation

If SPX breaks below 7,350 or meaningfully breaks below a relevant recent low, especially when accompanied by:

- Rising VVIX.
- Renewed VIX term structure inversion.
- Persistent deterioration in the VIX/VIX3M ratio.

Immediately issue:

**WARNING — Potential Bottom-Buying Strategy Invalidation. Suspend Mechanical Accumulation and Reassess Market Conditions.**

Do not automatically interpret a breakdown as a cheaper buying opportunity.

### Scenario D — Trend Confirmation

Observation zone: SPX 7,650–7,680.

If SPX recovers without revisiting the lower observation zones, issue a **Trend Confirmation — Evaluate Partial Position Re-entry** alert only when:

- A breakout is verified using reliable market data.
- SPX demonstrates that it can sustain the breakout.
- Volatility term structure and VVIX conditions support the recovery.

A breakout alone does not justify unconditional buying.

### Dynamic Price-Level Adjustment

All price levels above originate from November 9, 2026.

If market structure undergoes persistent material changes, or volatility term structure conditions change substantially:

- Explicitly identify outdated observation zones.
- Reassess relevant recent market lows and price structure.
- Avoid indefinitely applying obsolete price thresholds.
- Do not mechanically generate accumulation signals based on historical price zones.

Highlight uncertainty surrounding important scheduled economic releases. Verify the economic calendar before claiming that a specific release is scheduled.

## 8. Three-Level Market Bottom Classification

Every meaningful new alert must begin with one of the following classifications in plain language.

### Level 1 — No Reliable Bottom / Elevated Risk

Market conditions remain unstable, or evidence supporting a bottom is insufficient.

### Level 2 — Potential Bottom Formation / Confirmation Pending

Some stabilization signals have emerged, but confirmation remains incomplete.

### Level 3 — Potential Staged Accumulation Window / Not an Absolute Bottom

Multiple indicators support a potential accumulation opportunity. This does not guarantee that the ultimate market bottom has been established.

Every alert must also explicitly provide one of the following action assessments:

- **Consider a Small Incremental Addition Now**
- **Continue Waiting**
- **Suspend Accumulation / Potential Strategy Invalidation**

Do not declare a confirmed end to a bear market based solely on a single rebound, short-covering rally, or intraday volatility improvement.

## 9. Mandatory Alert Output Format

Every meaningful alert must include:

**Market Classification:** Level 1, Level 2, or Level 3.

**Action Assessment:** Consider a small incremental addition, continue waiting, or suspend accumulation.

**Trigger:** Explain the newly observed event, relevant price level, and direction of movement.

### Market Data

| Indicator | Required Information |
|---|---|
| SPX | Latest level and percentage change |
| VIX | Latest level and percentage change |
| VIX3M | Latest level and percentage change |
| R | VIX/VIX3M ratio |
| Spread | VIX minus VIX3M |
| VVIX | Latest level, daily change, and recent trend |
| DXY | Latest level, daily change, and 3-day/5-day trends |
| Inversion Duration | Consecutive completed trading days |

### Analysis

Explain:

- What has changed since the previous reliable observation.
- Whether volatility conditions confirm or contradict SPX price action.
- Whether DXY supports or contradicts the combined assessment.
- Why the event matters.
- Whether existing accumulation zones remain valid.
- The next confirmation requirement.
- The next strategy invalidation condition.

### Data Verification

Include:

- Actual market data date.
- Eastern Time timestamps.
- Known quote delays.
- Data source links.
- Missing or conflicting data.
- Confirmation status: Intraday Unconfirmed or Official Closing Confirmation.

## 10. Notification and Risk Management Rules

- Send notifications only when a specified condition is triggered or the overall market classification materially changes.
- Do not repeat previously reported events without a meaningful new development.
- Remain silent when no meaningful new signal occurs.
- Never suppress a valid new accumulation opportunity or material breakdown warning.
- Never present unverified observations as confirmed facts.
- Never fabricate missing market data.
- Do not confuse short-term stabilization with a confirmed long-term trend reversal.
- Treat all indicators as conditional evidence rather than guaranteed predictors.
- Do not execute trades automatically.
- All trading and position-management decisions remain under the user's control.

**Core Principle:**

Detect potential accumulation opportunities through price stabilization, volatility term structure normalization, declining volatility uncertainty, and supportive macroeconomic conditions—not simply because the market has become cheaper.
