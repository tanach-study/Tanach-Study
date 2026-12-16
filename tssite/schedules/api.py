"""The public surface of `tssite.schedules`: schedules and the days they skip."""

from tssite.schedules.daily import DailyPlan
from tssite.schedules.daily import plan_for as daily_plan
from tssite.schedules.days import DayKind, DayPlan, PartRef
from tssite.schedules.holidays import (
    DAY_TYPE_KEYS,
    DAY_TYPES,
    GROUPS,
    Calendar,
    SkipRules,
    compute_skip_days,
    is_holiday_skip,
    schedule_today,
)
from tssite.schedules.models import Schedule, SchedulePause
from tssite.schedules.parasha import Week, week_for, weeks_credit
from tssite.schedules.parasha import daily_plan as daily_parasha_plan
from tssite.schedules.weekly import PARASHOT, WeeklyParasha, parasha_of_week

__all__ = [
    "DAY_TYPES",
    "DAY_TYPE_KEYS",
    "GROUPS",
    "PARASHOT",
    "Calendar",
    "DailyPlan",
    "DayKind",
    "DayPlan",
    "PartRef",
    "Schedule",
    "SchedulePause",
    "SkipRules",
    "Week",
    "WeeklyParasha",
    "compute_skip_days",
    "daily_parasha_plan",
    "daily_plan",
    "is_holiday_skip",
    "parasha_of_week",
    "schedule_today",
    "week_for",
    "weeks_credit",
]
