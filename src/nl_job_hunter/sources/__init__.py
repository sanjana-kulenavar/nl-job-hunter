from __future__ import annotations

from .adzuna import AdzunaSource
from .arbeitnow import ArbeitnowSource
from .ats import ATSSource
from .base import JobSource, SourceBlocked, SourceContext, SourceSkipped
from .dutchstartupjobs import DutchStartupJobsSource
from .glassdoor import GlassdoorSource
from .himalayas import HimalayasSource
from .iamexpat import IamExpatSource
from .indeed import IndeedSource
from .jobbird import JobbirdSource
from .jobicy import JobicySource
from .jooble import JoobleSource
from .linkedin import LinkedInSource
from .monsterboard import MonsterboardSource
from .nationalevacaturebank import NationaleVacaturebankSource
from .ottajobs import OttaSource
from .recruiter_pages import RecruiterPagesSource
from .relocate import RelocateSource
from .remoteok import RemoteOKSource
from .remotive import RemotiveSource
from .welcometothejungle import WelcomeToTheJungleSource
from .wellfound import WellfoundSource
from .werkzoeken import WerkzoekenSource
from .weworkremotely import WeWorkRemotelySource

ALL_SOURCES: dict[str, JobSource] = {
    source.name: source
    for source in [
        AdzunaSource(),
        ArbeitnowSource(),
        ATSSource(),
        DutchStartupJobsSource(),
        GlassdoorSource(),
        HimalayasSource(),
        IamExpatSource(),
        IndeedSource(),
        JobicySource(),
        JobbirdSource(),
        JoobleSource(),
        LinkedInSource(),
        MonsterboardSource(),
        NationaleVacaturebankSource(),
        OttaSource(),
        RecruiterPagesSource(),
        RelocateSource(),
        RemoteOKSource(),
        RemotiveSource(),
        WerkzoekenSource(),
        WelcomeToTheJungleSource(),
        WellfoundSource(),
        WeWorkRemotelySource(),
    ]
}


def get_source(name: str) -> JobSource:
    try:
        return ALL_SOURCES[name]
    except KeyError as exc:
        raise KeyError(
            f"Unknown source {name!r}. Available: {', '.join(sorted(ALL_SOURCES))}"
        ) from exc


__all__ = [
    "ALL_SOURCES",
    "JobSource",
    "SourceBlocked",
    "SourceContext",
    "SourceSkipped",
    "get_source",
]
