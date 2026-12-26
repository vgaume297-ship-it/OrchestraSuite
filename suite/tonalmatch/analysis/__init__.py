"""Analyse et calcul d'égalisation de TonalMatch.

* ``spectrum`` : mesure (FFT, bandes, statistiques de sections) — phase 1 ;
* ``eq`` : moteur de calcul des paramètres d'égalisation — phases 2 à 4 ;
* ``render`` : application réelle des filtres, mesures de sortie, A/B — phase 5 ;
* ``target`` : cibles enregistrées, cible composite et mélangeur (B3).
"""

from .spectrum import (  # noqa: F401
    Analysis,
    BandSet,
    band_edges,
    analyze_audio,
    analyze_file,
)
from .target import (  # noqa: F401
    Spectrum,
    composite,
    blend,
)
from .eq import (  # noqa: F401
    compute_eq,
    evaluate_filters,
    verification,
    design_biquads,
    band_response_db,
    MAX_FILTERS,
    TARGET_RMS_DB,
    PROFILES,
    DEFAULT_PROFILE,
)
from .render import (  # noqa: F401
    apply_eq,
    integrated_loudness,
    sos_matrix,
    true_peak_db,
    gain_for_preview,
)
