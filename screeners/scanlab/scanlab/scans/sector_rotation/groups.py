"""Groups for the scan #4 sector gate.

Sectors: Invesco equal-weight ETF (primary) + cap-weight SPDR, mapped by FMP sector.
Industries: SPDR S&P industry ETFs (modified equal weight) where they exist, plus the user's
cap-weight/theme ETFs, mapped by FMP industry. Themes with no FMP industry use ETF holdings.
"""

from __future__ import annotations

from scanlab.sectors import GroupSpec as G

INS = ("Insurance - Property & Casualty", "Insurance - Life", "Insurance - Diversified", "Insurance - Brokers",
       "Insurance - Specialty", "Insurance - Reinsurance")

GROUPS: list[G] = [
    # --- 11 GICS sectors -------------------------------------------------------------------------
    G("Technology", "RSPT", "XLK", sector="Technology"),
    G("Health Care", "RSPH", "XLV", sector="Healthcare"),
    G("Financials", "RSPF", "XLF", sector="Financial Services"),
    G("Consumer Discretionary", "RSPD", "XLY", sector="Consumer Cyclical"),
    G("Consumer Staples", "RSPS", "XLP", sector="Consumer Defensive"),
    G("Energy", "RSPG", "XLE", sector="Energy"),
    G("Industrials", "RSPN", "XLI", sector="Industrials"),
    G("Materials", "RSPM", "XLB", sector="Basic Materials"),
    G("Utilities", "RSPU", "XLU", sector="Utilities"),
    G("Real Estate", "RSPR", "XLRE", sector="Real Estate"),
    G("Communication Services", "RSPC", "XLC", sector="Communication Services"),
    # --- industries (by FMP industry) --------------------------------------------------------------
    G("Semiconductors", "XSD", "SMH", industries=("Semiconductors",)),
    G("Software", "XSW", "IGV", industries=("Software - Application", "Software - Infrastructure",
                                             "Software - Services")),
    G("Internet", None, "FDN", industries=("Internet Content & Information",)),
    G("Telecom", "XTL", "IYZ", industries=("Telecommunications Services",)),
    G("E-Sports & Gaming", None, "ESPO", industries=("Electronic Gaming & Multimedia",)),
    G("Biotech", "XBI", "IBB", industries=("Biotechnology",)),
    G("Health Devices", "XHE", "IHI", industries=("Medical - Devices", "Medical - Instruments & Supplies",
                                                   "Medical - Equipment & Services")),
    G("Large Pharma", None, "PPH", industries=("Drug Manufacturers - General",)),
    G("Health Services", "XHS", None, industries=("Medical - Care Facilities", "Medical - Healthcare Plans",
                                                   "Medical - Distribution",
                                                   "Medical - Healthcare Information Services")),
    G("Regional Banks", "KRE", None, industries=("Banks - Regional",)),
    G("Capital Markets", "KCE", None, industries=("Financial - Capital Markets", "Asset Management",
                                                   "Financial - Data & Stock Exchanges",
                                                   "Investment - Banking & Investment Services")),
    G("Insurance", "KIE", None, industries=INS),
    G("Aerospace & Defense", "XAR", "ITA", industries=("Aerospace & Defense",)),
    G("Transports", "XTN", None, industries=("Airlines, Airports & Air Services", "Integrated Freight & Logistics",
                                              "Trucking", "Railroads", "Marine Shipping")),
    G("Global Shipping", None, "BOAT", industries=("Marine Shipping",)),
    G("Homebuilders", "XHB", "ITB", industries=("Residential Construction", "Furnishings, Fixtures & Appliances",
                                                 "Home Improvement")),
    G("Retail", "XRT", None, industries=("Specialty Retail", "Apparel - Retail", "Department Stores",
                                          "Discount Stores", "Grocery Stores", "Auto - Dealerships")),
    G("Leisure & Travel", None, "PEJ", industries=("Travel Services", "Travel Lodging", "Leisure", "Restaurants")),
    G("Gaming & Casinos", None, "BETZ", industries=("Gambling, Resorts & Casinos",)),
    G("Metals & Mining", "XME", None, industries=("Steel", "Copper", "Aluminum", "Industrial Materials", "Coal")),
    G("Steel", None, "SLX", industries=("Steel",)),
    G("Copper Miners", None, "COPX", industries=("Copper",)),
    G("Gold Miners", None, "GDX", industries=("Gold", "Other Precious Metals")),
    G("Silver Miners", None, "SIL", industries=("Silver",)),
    G("Oil & Gas E&P", "XOP", None, industries=("Oil & Gas Exploration & Production", "Oil & Gas Integrated",
                                                 "Oil & Gas Refining & Marketing")),
    G("Oil Services", "XES", "OIH", industries=("Oil & Gas Equipment & Services", "Oil & Gas Drilling")),
    G("Energy MLPs / Midstream", None, "AMLP", industries=("Oil & Gas Midstream",)),
    G("Solar", None, "TAN", industries=("Solar", "Renewable Utilities")),
    # --- themes (membership = current ETF holdings) -------------------------------------------------
    G("Cybersecurity", None, "CIBR", holdings=("CIBR", "BUG")),
    G("Cloud Software", None, "WCLD", holdings=("WCLD", "CLOU")),
    G("Social Media", None, "SOCL", holdings=("SOCL",)),
    G("Digital Infrastructure", None, "IDGT", holdings=("IDGT",)),
    G("Defense Tech", None, "SHLD", holdings=("SHLD",)),
    G("US Infrastructure", None, "PAVE", holdings=("PAVE",)),
    G("Genomics", None, "ARKG", holdings=("ARKG",)),
    G("Dynamic Biotech", None, "PBE", holdings=("PBE",)),
    G("Water", None, "PHO", holdings=("PHO",)),
    G("Junior Gold Miners", None, "GDXJ", holdings=("GDXJ",)),
    G("Junior Silver Miners", None, "SILJ", holdings=("SILJ",)),
]
