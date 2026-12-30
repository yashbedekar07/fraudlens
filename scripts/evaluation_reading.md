**How to read this** (written by hand after the first run, nothing was changed because of it):

- **At 100 reviews per day the rule wins.** Both sides catch almost only frauds (416 and 417 of 417 alerts). But there are more frauds than reviews, so it matters *which* frauds come first. The rule orders them by amount, LightGBM by how sure it is. The rule therefore stops more money.
- **At 500 and 2,000 per day the two are practically equal.** The rule misses 2 of 1,052 frauds, LightGBM none; the cost difference is far inside its interval.
- **Machine learning adds little when the drain signal is allowed**, because one simple rule already finds nearly all PaySim fraud.
- **Without the drain signal LightGBM is clearly better than its rule** at 500 and 2,000 per day; at 100 per day it is cheaper, but not clearly. Logistic regression is not better everywhere: at 2,000 per day the amount-only rule is cheaper.
- **Idea for later, not tested here:** order the queue by risk estimate times amount. The idea came from these test results, and the later period (steps 601-743) has already been scored in this report too. **No unused PaySim period remains.** Any future result for this idea on PaySim is therefore exploratory, not a confirmed improvement. Confirming it would need new data.
