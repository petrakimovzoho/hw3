"""The worker configuration and the JSON evidence saved by lesson 3.4."""

from pydantic import BaseModel

from batch_costs import PictureReview
from batch_jobs import Order
from module2 import LLMPrice

DEFAULT_CHECKPOINT_SIZE = 5


class Limits(BaseModel):
    """Limits and GPU price supplied in the notebook."""

    budget_usd: float
    timeout_minutes: float
    min_acceptance: float
    spot_rate: float


class RunConfig(BaseModel):
    """The manifest ties this run name and its checkpoint signals to one set of inputs."""

    orders: list[Order]
    limits: Limits
    worker_deadline: float
    checkpoint_size: int = DEFAULT_CHECKPOINT_SIZE
    judge_usd_per_million: LLMPrice


class LimitsSummary(BaseModel):
    """The decisions, counts, and cost evidence written to summary.json."""

    run_id: str
    job_id: str
    job_state: str
    stop_reason: str
    limits: Limits
    queued: int
    order_ids: list[str]
    generated: int
    generated_ids: list[str]
    generation_failures: int
    reviewed: int
    awaiting_review: int
    accepted: int
    not_accepted: int
    acceptance_rate: float | None
    reviews: list[PictureReview]
    unstarted: int
    unstarted_ids: list[str]
    created: str
    ended: str
    elapsed_seconds: float
    time_basis: str
    judge_model: str
    judge_usd_per_million: LLMPrice
    estimated_gpu_usd: float
    estimated_judge_usd: float
    estimated_cost_usd: float
    error: str | None = None
