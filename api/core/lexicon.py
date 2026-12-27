"""A small, honest drug lexicon.

It is not a formulary. It exists for two jobs: flag a drug name the scribe has
never seen, and catch a prescription whose drug class matches a recorded
allergy. Unknown names are flagged, never corrected.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

# brand or generic (lowercase) -> (generic, class)
DRUGS: Dict[str, Tuple[str, str]] = {
    # paracetamol
    "dolo": ("paracetamol", "paracetamol"),
    "dolo 650": ("paracetamol", "paracetamol"),
    "calpol": ("paracetamol", "paracetamol"),
    "crocin": ("paracetamol", "paracetamol"),
    "pacimol": ("paracetamol", "paracetamol"),
    "paracetamol": ("paracetamol", "paracetamol"),
    "acetaminophen": ("paracetamol", "paracetamol"),
    # nsaids
    "combiflam": ("ibuprofen + paracetamol", "nsaid"),
    "brufen": ("ibuprofen", "nsaid"),
    "ibuprofen": ("ibuprofen", "nsaid"),
    "zerodol": ("aceclofenac", "nsaid"),
    "zerodol-sp": ("aceclofenac + paracetamol + serratiopeptidase", "nsaid"),
    "hifenac": ("aceclofenac", "nsaid"),
    "nise": ("nimesulide", "nsaid"),
    "nimulid": ("nimesulide", "nsaid"),
    "meftal": ("mefenamic acid", "nsaid"),
    "meftal-spas": ("mefenamic acid + dicyclomine", "nsaid"),
    "diclofenac": ("diclofenac", "nsaid"),
    "voveran": ("diclofenac", "nsaid"),
    "naprosyn": ("naproxen", "nsaid"),
    "etoshine": ("etoricoxib", "nsaid"),
    "aspirin": ("aspirin", "nsaid"),
    "ecosprin": ("aspirin", "nsaid"),
    # penicillin / cephalosporin
    "augmentin": ("amoxicillin + clavulanic acid", "penicillin"),
    "clavam": ("amoxicillin + clavulanic acid", "penicillin"),
    "mox": ("amoxicillin", "penicillin"),
    "amoxyclav": ("amoxicillin + clavulanic acid", "penicillin"),
    "amoxicillin": ("amoxicillin", "penicillin"),
    "taxim": ("cefotaxime", "cephalosporin"),
    "monocef": ("ceftriaxone", "cephalosporin"),
    "ceftum": ("cefuroxime", "cephalosporin"),
    "cefakind": ("cefixime", "cephalosporin"),
    "zifi": ("cefixime", "cephalosporin"),
    "mahaflox": ("ofloxacin", "fluoroquinolone"),
    "oflox": ("ofloxacin", "fluoroquinolone"),
    "o2": ("ofloxacin + ornidazole", "fluoroquinolone"),
    "zanocin": ("ofloxacin", "fluoroquinolone"),
    "cifran": ("ciprofloxacin", "fluoroquinolone"),
    "levoflox": ("levofloxacin", "fluoroquinolone"),
    # macrolide
    "azithral": ("azithromycin", "macrolide"),
    "azee": ("azithromycin", "macrolide"),
    "azithromycin": ("azithromycin", "macrolide"),
    "claribid": ("clarithromycin", "macrolide"),
    # sulfonamide
    "septran": ("sulfamethoxazole + trimethoprim", "sulfonamide"),
    "bactrim": ("sulfamethoxazole + trimethoprim", "sulfonamide"),
    "sulfamethoxazole": ("sulfamethoxazole", "sulfonamide"),
    "cotrimoxazole": ("sulfamethoxazole + trimethoprim", "sulfonamide"),
    # nitroimidazole
    "flagyl": ("metronidazole", "nitroimidazole"),
    "metrogyl": ("metronidazole", "nitroimidazole"),
    "ornof": ("ornidazole", "nitroimidazole"),
    # antidiabetics
    "glycomet": ("metformin", "biguanide"),
    "glyciphage": ("metformin", "biguanide"),
    "metformin": ("metformin", "biguanide"),
    "glimestar": ("glimepiride", "sulfonylurea"),
    "amaryl": ("glimepiride", "sulfonylurea"),
    "januvia": ("sitagliptin", "dpp4"),
    "galvus": ("vildagliptin", "dpp4"),
    "forxiga": ("dapagliflozin", "sglt2"),
    "jardiance": ("empagliflozin", "sglt2"),
    "lantus": ("insulin glargine", "insulin"),
    "novomix": ("insulin aspart", "insulin"),
    "mixtard": ("insulin", "insulin"),
    "human mixtard": ("insulin", "insulin"),
    # cardiac
    "telma": ("telmisartan", "arb"),
    "telmisartan": ("telmisartan", "arb"),
    "olmesar": ("olmesartan", "arb"),
    "amlong": ("amlodipine", "ccb"),
    "amlopres": ("amlodipine", "ccb"),
    "stamlo": ("amlodipine", "ccb"),
    "cilacar": ("cilnidipine", "ccb"),
    "metolar": ("metoprolol", "beta_blocker"),
    "aten": ("atenolol", "beta_blocker"),
    "cardace": ("ramipril", "ace_inhibitor"),
    "rosuvas": ("rosuvastatin", "statin"),
    "atorva": ("atorvastatin", "statin"),
    "clopilet": ("clopidogrel", "antiplatelet"),
    "deplatt": ("clopidogrel", "antiplatelet"),
    # gi
    "pan": ("pantoprazole", "ppi"),
    "pan-d": ("pantoprazole + domperidone", "ppi"),
    "pantop": ("pantoprazole", "ppi"),
    "omez": ("omeprazole", "ppi"),
    "razo": ("rabeprazole", "ppi"),
    "rantac": ("ranitidine", "h2ra"),
    "emeset": ("ondansetron", "antiemetic"),
    "ondem": ("ondansetron", "antiemetic"),
    "vomikind": ("ondansetron", "antiemetic"),
    "dompan": ("domperidone + pantoprazole", "antiemetic"),
    "cremaffin": ("liquid paraffin + milk of magnesia", "laxative"),
    "duphalac": ("lactulose", "laxative"),
    "looz": ("lactulose", "laxative"),
    "isabgol": ("psyllium husk", "laxative"),
    "cyclopam": ("dicyclomine + paracetamol", "antispasmodic"),
    "drotin": ("drotaverine", "antispasmodic"),
    "buscopan": ("hyoscine", "antispasmodic"),
    "librax": ("chlordiazepoxide + clidinium", "antispasmodic"),
    # respiratory / allergy
    "sinarest": ("paracetamol + phenylephrine + chlorpheniramine", "antihistamine"),
    "cheston": ("cetirizine", "antihistamine"),
    "levocet": ("levocetirizine", "antihistamine"),
    "allegra": ("fexofenadine", "antihistamine"),
    "avil": ("pheniramine", "antihistamine"),
    "montair": ("montelukast", "leukotriene"),
    "montek": ("montelukast", "leukotriene"),
    "asthalin": ("salbutamol", "bronchodilator"),
    "duolin": ("salbutamol + ipratropium", "bronchodilator"),
    "foracort": ("formoterol + budesonide", "steroid_inhaler"),
    "budecort": ("budesonide", "steroid_inhaler"),
    "seroflo": ("salmeterol + fluticasone", "steroid_inhaler"),
    "deriphyllin": ("etophylline + theophylline", "bronchodilator"),
    "ascoril": ("cough syrup", "cough"),
    "grilinctus": ("cough syrup", "cough"),
    # steroid / others
    "betnesol": ("betamethasone", "steroid"),
    "omnacortil": ("prednisolone", "steroid"),
    "wysolone": ("prednisolone", "steroid"),
    "thyronorm": ("levothyroxine", "thyroid"),
    "eltroxin": ("levothyroxine", "thyroid"),
    "shelcal": ("calcium + vitamin d3", "supplement"),
    "calcium sandoz": ("calcium", "supplement"),
    "zincovit": ("multivitamin + zinc", "supplement"),
    "becosules": ("b-complex", "supplement"),
    "neurobion": ("b-complex", "supplement"),
    "livogen": ("iron + folic acid", "supplement"),
    "orofer": ("iron", "supplement"),
    "albendazole": ("albendazole", "anthelmintic"),
    "zentel": ("albendazole", "anthelmintic"),
    "fluconazole": ("fluconazole", "antifungal"),
    "forcan": ("fluconazole", "antifungal"),
    "candid": ("clotrimazole", "antifungal"),
    "ors": ("oral rehydration salts", "ors"),
    "electral": ("oral rehydration salts", "ors"),
}

# allergy words -> drug classes they rule out
ALLERGY_TERMS: Dict[str, List[str]] = {
    "sulfa": ["sulfonamide"],
    "sulfonamide": ["sulfonamide"],
    "septran": ["sulfonamide"],
    "bactrim": ["sulfonamide"],
    "sulfamethoxazole": ["sulfonamide"],
    "cotrimoxazole": ["sulfonamide"],
    "penicillin": ["penicillin"],
    "amoxicillin": ["penicillin"],
    "augmentin": ["penicillin"],
    "clavam": ["penicillin"],
    "nsaid": ["nsaid"],
    "ibuprofen": ["nsaid"],
    "diclofenac": ["nsaid"],
    "aspirin": ["nsaid"],
    "brufen": ["nsaid"],
    "macrolide": ["macrolide"],
    "azithromycin": ["macrolide"],
    "azithral": ["macrolide"],
    "cephalosporin": ["cephalosporin"],
    "cefixime": ["cephalosporin"],
    "fluoroquinolone": ["fluoroquinolone"],
    "ciprofloxacin": ["fluoroquinolone"],
    "ofloxacin": ["fluoroquinolone"],
    "metronidazole": ["nitroimidazole"],
    "flagyl": ["nitroimidazole"],
}

# cross-reactivity worth a caution, not a block
CAUTION_PAIRS = {
    ("penicillin", "cephalosporin"),
}


def lookup(name: str) -> Optional[Tuple[str, str]]:
    """Return (generic, class) for a spoken drug name, or None if unknown."""
    key = " ".join(name.lower().replace("-", " ").split())
    if key in DRUGS:
        return DRUGS[key]
    # tolerate "dolo650", "azithral500" and a trailing strength
    squashed = key.replace(" ", "")
    for k, v in DRUGS.items():
        if k.replace(" ", "") == squashed:
            return v
    for k, v in sorted(DRUGS.items(), key=lambda kv: -len(kv[0])):
        if key.startswith(k + " ") or key == k:
            return v
    return None


def classes_for_allergy(text: str) -> List[str]:
    t = text.lower()
    out: List[str] = []
    for term, classes in ALLERGY_TERMS.items():
        if term in t:
            out.extend(classes)
    return sorted(set(out))
