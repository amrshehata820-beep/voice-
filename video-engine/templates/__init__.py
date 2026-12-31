"""Template registry. Eight templates, four style families, one engine."""
from .hikayat import HikayatOrnament, HikayatPanel
from .modern import ModernUI, ModernCut
from .sakina import Sakina, SakinaBloom
from .recipe import RecipeTemplate
from .story import StoryVisual, StoryCards

REGISTRY = {c.NAME: c for c in [
    HikayatOrnament, HikayatPanel,
    ModernUI, ModernCut,
    Sakina, SakinaBloom,
    StoryVisual, StoryCards,
    RecipeTemplate,
]}

ORDER = ["recipe", "hikayat_ornament", "hikayat_panel", "modern_ui", "modern_cut",
         "sakina", "sakina_bloom", "story_visual", "story_cards"]

FAMILIES = {
    "hikayat": "حكايات أصحاب النبي (كحلي/ذهبي، زخرفة، إيقاع هادي)",
    "modern": "مودرن سريع (أسود/أبيض/أخضر، UI وأرقام)",
    "sakina": "تأملي (داكن، خط كبير، مساحات فاضية)",
    "story": "سرد قصصي (رسمة + كابشن + انتقالات ناعمة)",
}
