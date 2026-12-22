# Machine Learning (`ml/`)

**Status:** Phase 0 placeholder — **no ML code or trained models exist.**  
**Target Phase:** Phase 7 (Post-MVP Machine Learning)  
**Planned Stack:** Scikit-learn, Pandas, NumPy

Planned responsibilities:
- Leak-free temporal feature builders (`max(feature_ts) <= T_0 < min(label_ts)`).
- K-Means segmentation, churn classification, purchase propensity, and customer value regression.
- Model versioning and evaluation metadata persisted to `ml_models`; append-only prediction history persisted to `customer_predictions`.

See [ML_DESIGN.md](../docs/ml/ML_DESIGN.md).
