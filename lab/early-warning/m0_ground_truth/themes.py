"""Theme rules for M0: which US ETFs count as thematic, and which theme each one carries.

A theme is cross-sector and names a change (a technology, a resource shift, a behaviour). Plain
sectors (technology, biotech, semiconductors, gold miners), regions, styles and ESG are not themes.
A fund counts for every theme its name matches.
"""

import re

# theme -> regex on the fund's series name (case-insensitive)
THEMES: dict[str, str] = {
    "Hydrogen and fuel cells": r"hydrogen|fuel cell|\bH2\b",
    "Lithium and batteries": r"lithium|batter(y|ies)|energy storage|battery metals",
    "Electric and autonomous vehicles": r"electric vehicle|\bEVs?\b|autonomous|self[- ]driving|future mobility|smart mobility|electrification of transport|cleaner transport",
    "Solar energy": r"\bsolar\b",
    "Wind energy": r"\bwind\b",
    "Uranium and nuclear": r"uranium|nuclear",
    "Clean energy": r"clean energy|clean power|renewable|alternative energy|green energy|clean tech|cleantech|energy transition",
    "Smart grid and electrification": r"smart grid|grid infrastructure|electrification|power infrastructure",
    "Carbon and climate": r"\bcarbon\b|climate|net[- ]zero|paris[- ]aligned|low emission|decarboni|environmental solutions",
    "Water": r"\bwater\b",
    "Rare earths and critical metals": r"rare earth|critical (metals|materials|minerals)|strategic metals|copper miners|copper and metals",
    "Robotics and automation": r"robot|automation|intelligent machines",
    "Artificial intelligence": r"artificial intelligence|\bA\.?I\.?\b|machine learning|generative|\bAIQ\b",
    "Cybersecurity": r"cyber|internet security|privacy",
    "Cloud computing": r"\bcloud\b",
    "Big data and data centers": r"big data|data cent(er|re)s?|digital infrastructure|exponential data|data and digital",
    "Internet of things": r"internet of things|\bIoT\b",
    "5G and next-gen networks": r"\b5G\b|next[- ]gen(eration)? (network|connectivity)|connective technolog|indxx nextg",
    "Fintech and digital payments": r"fintech|financial technology|digital payments?|mobile payments?|\bpayments\b",
    "Blockchain and crypto": r"blockchain|bitcoin|crypto|digital assets?|\bether(eum)?\b|\bweb ?3\b|nexgen economy|onchain",
    "Genomics and gene editing": r"genom|\bgene\b|crispr|precision medicine|biorevolution",
    "Digital health and telemedicine": r"telemedicine|telehealth|digital health|health ?tech",
    "Aging population": r"\baging\b|longevity|silver economy|long-term care",
    "Millennials and Gen Z": r"millennial|gen ?z\b|next gen consumer",
    "Social media": r"social media",
    "E-commerce": r"e-?commerce|online retail|internet retail|disruptive commerce",
    "Video games and esports": r"video gam|esports|e-sports|\bgaming\b",
    "Space economy": r"\bspace\b|satellite",
    "Drones": r"\bdrone",
    "3D printing": r"3d print|additive manufacturing",
    "Cannabis": r"cannabis|marijuana|\bhemp\b",
    "Metaverse and VR": r"metaverse|virtual reality|augmented reality|\bVR\b",
    "Quantum computing": r"quantum",
    "Infrastructure buildout": r"infrastructure",
    "Agriculture and food innovation": r"agribusiness|agricultur|future of food|alternative protein|food innovation|\bfarm|agtech|food security|organics",
    "Pet economy": r"\bpets?\b|pet care",
    "Sports betting and iGaming": r"sports betting|igaming|online gambling",
    "Education technology": r"education|edtech",
    "Future of work": r"work from home|remote work|future of work|gig economy|sharing economy|virtual work|on-demand|@home",
    "Lidar": r"lidar",
    "Smart cities": r"smart cit",
    "Obesity and GLP-1": r"obesity|glp-?1|weight loss",
    "Psychedelics and mental health": r"psychedelic|altered experience|\bPSYK\b|mental health",
    "Nanotechnology": r"nanotech",
    "Reshoring and supply chains": r"reshoring|onshoring|nearshoring|made in america|supply chain",
    "Defense technology": r"defen[cs]e tech|future of defen|future of warfare",
    "Luxury": r"\bluxury\b",
    "Pandemic and vaccines": r"biothreat|treatments, testing|\bmrna\b|vaccine",
    "Ocean health": r"\bocean(?! tomo)",
    "Subscription economy": r"subscription economy",
}

# derivatives, income wrappers and single-stock products follow a theme, they never start one
EXCLUDE = re.compile(
    r"daily|bull|bear|\bultra|\bAI[- ](enhanced|powered|driven)|\b[123]x\b|leveraged|inverse|\bshort\b|covered call|premium income|option income|"
    r"buffer|yieldmax|weeklypay|single stock|\bincome\b|quantum-ise|quantumshares",
    re.I,
)

_COMPILED = [(name, re.compile(pattern, re.I)) for name, pattern in THEMES.items()]


def themes_of(fund_name: str) -> list[str]:
    """Every theme whose pattern matches the fund name ("Robotics & AI" counts for both); [] when excluded."""
    if EXCLUDE.search(fund_name):
        return []
    return [name for name, rx in _COMPILED if rx.search(fund_name)]
