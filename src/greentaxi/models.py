"""Model zoo: every model is a pipeline over dict records, so serving needs no extra code."""

from lightgbm import LGBMRegressor
from sklearn.base import RegressorMixin
from sklearn.dummy import DummyRegressor
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline, make_pipeline

from greentaxi import config


def build(name: str) -> Pipeline:
    estimators: dict[str, RegressorMixin] = {
        "mean_baseline": DummyRegressor(strategy="mean"),
        "linear_regression": LinearRegression(),
        "lightgbm": LGBMRegressor(
            n_estimators=300,
            learning_rate=0.05,
            num_leaves=63,
            random_state=config.SEED,
            n_jobs=1,
            verbose=-1,
        ),
    }
    if name not in estimators:
        raise KeyError(f"unknown model {name!r}; choose from {sorted(estimators)}")
    return make_pipeline(DictVectorizer(), estimators[name])


MODEL_NAMES = ["mean_baseline", "linear_regression", "lightgbm"]
