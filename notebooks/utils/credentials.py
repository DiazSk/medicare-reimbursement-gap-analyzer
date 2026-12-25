from pyspark.sql import Column, functions as F

# CMS assigns every individual a specialty; these three name the credential outright.
SPECIALTY_TIERS = {
    "Nurse Practitioner": "Nurse Practitioner",
    "Physician Assistant": "Physician Assistant",
    "Certified Registered Nurse Anesthetist (CRNA)": "Nurse Anesthetist (CRNA)",
}
TIERS = ("Physician (MD/DO)", "Nurse Practitioner", "Physician Assistant",
         "Nurse Anesthetist (CRNA)", "Specialist", "Other/Unknown")

# Whole tokens only, with an optional space inside each ("M D"). MBBS, MBBCh and MBChB
# are the medical degree most countries outside North America award.
_PHYSICIAN = r"(^|[^A-Z])(M\s?D|D\s?O|MBBS|MBBCH|MBCHB)($|[^A-Z])"
_SPECIALIST = r"(^|[^A-Z])(O\s?D|D\s?P\s?M|D\s?D\s?S|D\s?M\s?D|D\s?C)($|[^A-Z])"


def provider_tier(specialty: Column, credentials: Column) -> Column:
    """Credential tier from the CMS specialty first, then the free-text credential.

    The credential alone is not enough. Nurse practitioners file APRN-CNP, CRNP, ARNP and
    dozens more, and a parser that listed a few of them dropped 41.5% of NPs in 2023.
    Never NULL: anyone unmatched, including a blank credential, is 'Other/Unknown'.
    """
    text = F.regexp_replace(F.upper(F.coalesce(credentials, F.lit(""))), r"\.", "")
    tier = F.when(F.lit(False), F.lit(""))
    for name, label in SPECIALTY_TIERS.items():
        tier = tier.when(specialty == name, label)
    return (tier.when(text.rlike(_PHYSICIAN), "Physician (MD/DO)")
                .when(text.rlike(_SPECIALIST), "Specialist")
                .otherwise("Other/Unknown"))
