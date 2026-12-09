"""Sample insurance policies, drawn as realistic policy documents (dummy_data/render.py): the
insurer's letterhead, the schedule with the insured risk, a cover table with sums insured and
deductibles, the premium with its tax, the exclusions, special conditions, terms and small
print, two or three A4 pages, each in the insurer's language (Danish, Swedish, English).

The same policies as in the hippo project (its dummy_data/policies.py), so the demo tells one
story. HORSE compares two versions of a policy: dummy_data/renewals.py makes last year's
version of some of these, with known differences, and the pairs.

The insurers are real companies; everything else (addresses, registration and policy
numbers, people, policyholders, amounts, contacts on .example domains) is made up, and every
page says it is a fictional sample.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

import pymupdf

from .answers import write_expected
from .render import PageStyle, Writer, address_and_facts, letterhead, signature

Amount = float | str | None  # a number (formatted with the currency), text as printed, or none


# ---------------------------------------------------------------- formats

def money_dk(x: float) -> str:  # 38.450,00
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def money_se(x: float) -> str:  # 64 300,00
    return f"{x:,.2f}".replace(",", " ").replace(".", ",")


def money_en(x: float) -> str:  # 18,400.00
    return f"{x:,.2f}"


@dataclass(frozen=True)
class Language:
    """The words and formats of a policy document in one language."""

    title: str  # the document's title, e.g. "POLICE"
    holder: str
    number: str
    customer_no: str
    issued: str
    reason: str
    reason_new: str
    broker: str
    period: str
    period_text: str  # "{start} - {end}, begge dage inkl." with {start} {end}
    main_due: str
    main_due_text: str
    payment: str
    payment_text: str
    risk: str
    cover: str
    cover_header: tuple[str, str, str]
    included: str
    no_deductible: str
    premium: str
    premium_header: tuple[str, str]
    premium_row: str  # annual premium before tax
    tax_free: str
    total_row: str
    premium_note: str
    exclusions: str
    exclusions_intro: str
    clauses: str
    terms: str
    terms_text: str  # "{terms}" is the insurer's conditions
    info: str
    greeting: str
    page: str  # "Side {n} af {total}"
    sample: str  # every page: a fictional sample
    money: Callable[[float], str]
    day: Callable[[date], str]
    currency_before: bool  # GBP 1,000.00 (True) or 1.000,00 kr. (False)
    currency_word: str  # kr. / SEK / GBP


def danish() -> Language:
    return Language(
        "POLICE", "Forsikringstager", "Policenummer", "Kundenummer", "Udstedt", "Udstedelsesårsag", "Ny police",
        "Forsikringsmægler", "Forsikringsperiode", "{start} - {end}, begge dage inkl.", "Hovedforfald", "1. januar",
        "Betaling", "Årligt forud, via forsikringsmægler", "Det forsikrede", "Dækning, forsikringssummer og selvrisiko",
        ("Dækning", "Forsikringssum", "Selvrisiko pr. skade"), "Inkluderet", "Ingen", "Præmie", ("Specifikation", "Beløb"),
        "Årlig præmie ekskl. afgifter", "Afgiftsfri", "Årlig præmie inkl. afgifter",
        "Præmien opkræves særskilt. Afgifter til staten følger de til enhver tid gældende satser.",
        "Væsentlige undtagelser", "Forsikringen dækker blandt andet ikke:", "Særlige vilkår",
        "Forsikringsbetingelser",
        "For forsikringen gælder {terms} samt de særlige vilkår i denne police. Ved uoverensstemmelse går "
        "policens særlige vilkår forud for betingelserne. Forsikringssummer, selvrisici og præmie indeksreguleres "
        "hvert år ved hovedforfald efter Danmarks Statistiks indeks.",
        "Vigtig information", "Med venlig hilsen", "Side {n} af {total}",
        "Fiktivt eksempel til test - ikke en gyldig police.",
        money_dk, lambda d: d.strftime("%d.%m.%Y"), False, "kr.",
    )


def swedish() -> Language:
    return Language(
        "FÖRSÄKRINGSBREV", "Försäkringstagare", "Försäkringsnummer", "Kundnummer", "Utfärdat", "Orsak", "Nyteckning",
        "Försäkringsmäklare", "Försäkringstid", "{start} - {end}", "Huvudförfallodag", "1 januari", "Betalning",
        "Helårsbetalning via försäkringsmäklaren", "Det försäkrade", "Omfattning, försäkringsbelopp och självrisk",
        ("Moment", "Försäkringsbelopp", "Självrisk"), "Ingår", "Ingen", "Premie", ("Specifikation", "Belopp"), "Årspremie exkl. skatt",
        "Ingen premieskatt", "Årspremie inkl. skatt",
        "Premien aviseras separat. Skatt tas ut enligt gällande lag.",
        "Viktiga undantag", "Försäkringen gäller bland annat inte för:", "Särskilda villkor", "Villkor",
        "För försäkringen gäller {terms} samt de särskilda villkoren i detta försäkringsbrev. Försäkringsbelopp och "
        "premie räknas om varje år på huvudförfallodagen.",
        "Viktig information", "Med vänlig hälsning", "Sida {n} av {total}",
        "Fiktivt exempel för test - inte ett giltigt försäkringsbrev.",
        money_se, lambda d: d.isoformat(), False, "SEK",
    )


def english() -> Language:
    return Language(
        "POLICY SCHEDULE", "Policyholder", "Policy number", "Client reference", "Date of issue", "Reason for issue",
        "New business", "Broker", "Period of insurance", "{start} to {end} (both days inclusive)", "Renewal date",
        "1 January", "Payment", "Annual, via your broker", "The insured", "Cover, limits and excesses",
        ("Section", "Sum insured / limit", "Excess each claim"), "Included", "Nil", "Premium", ("Breakdown", "Amount"),
        "Annual premium (excluding Insurance Premium Tax)", "Not subject to IPT", "Total annual premium",
        "The premium is invoiced separately. Insurance Premium Tax is charged at the current rate.",
        "Main exclusions", "This policy does not cover, among other things:", "Endorsements", "Policy wording",
        "This schedule forms part of the policy and must be read together with {terms} and the endorsements "
        "shown. Where they differ, the endorsements apply. Please check this schedule and tell your broker at "
        "once if anything is incorrect.",
        "Important information", "Yours sincerely", "Page {n} of {total}",
        "Fictional sample for testing - not a valid policy.",
        money_en, lambda d: d.strftime("%d/%m/%Y"), True, "GBP",
    )


@dataclass(frozen=True)
class Policy:
    number: str
    description: str  # the kind of cover, as on HIRO's invoice line
    line_of_business: str  # in English (PolicyValues.line_of_business)
    insured: str  # the insured object, as on HIRO's invoice line
    details: list[tuple[str, str]]  # the insured risk, as printed (label, value)
    rows: list[tuple[str, Amount, Amount]]  # the cover table: section, sum insured, deductible
    exclusions: list[str]
    premium: float  # annual, before tax: as billed on HIRO's invoice (except where noted)
    sum_insured: float | None  # the answer: the total sum insured or highest limit; None: no single sum
    deductible: float | None  # the answer: the deductible per claim ("Nil" / "Ingen" printed: 0.0); None: not stated
    tax: tuple[str, float] | None = None  # (label, amount) as on HIRO's invoice; None: tax free
    clauses: list[str] = field(default_factory=list)  # special conditions, printed as is
    issues: list[str] = field(default_factory=list)  # what a good read reports for the underwriter


@dataclass(frozen=True)
class Insurer:
    """One insurer's policies for one policyholder: one document (PDF) per policy."""

    folder: str
    name: str
    letterhead: list[str]  # address lines under the name
    footer: str  # registration and contact line at the bottom of every page
    contact: str  # the mail address the policies come from
    color: tuple[float, float, float]
    holder: list[str]  # name first, then the address
    customer_no: str
    broker: str
    issued: date
    currency: str
    language: Language
    terms: str
    info: list[tuple[str, str]]  # the small print: heading, text
    signer: str
    unit: str
    policies: list[Policy]
    period: tuple[date, date] = (date(2027, 1, 1), date(2027, 12, 31))


@dataclass(frozen=True)
class PolicySpec:
    """One sample policy: where its PDF goes, what it shows, and the correct answer."""

    insurer: Insurer
    policy: Policy
    folder: str
    filename: str
    title: str  # the PDF's title (document properties)
    expected: dict  # the answer file: the correct values (scalars only: list wording varies)
    cover: dict  # coverage_lines, exclusions, issues: what a good read finds


def insurers() -> list[Insurer]:
    """The policies behind HIRO's three sample premium invoices."""
    return [tryg(), lansforsakringar(), aviva()]


def tryg() -> Insurer:
    motor_excl = ["Skader sket under kørsel af en fører, der er påvirket af alkohol eller narkotika",
                  "Kørsel på bane, motorløb og øvelseskørsel", "Slitage, fejlkonstruktion og frostsprængning"]
    motor = lambda reg, model, chassis, year, weight: [  # noqa: E731
        ("Køretøj", model), ("Registreringsnummer", reg), ("Stelnummer", chassis),
        ("Årgang / tilladt totalvægt", f"{year} / {weight}"), ("Anvendelse", "Erhverv, kørsel for egen regning"),
        ("Fast fører", "Ingen - alle med gyldigt kørekort"),
    ]
    motor_rows = lambda deductible: [  # noqa: E731
        ("Lovpligtig ansvarsforsikring", "Ifølge færdselsloven", None),
        ("Kaskoforsikring", "Markedsværdi", deductible),
        ("Vejhjælp, Danmark og Europa", "Inkluderet", None),
    ]
    return Insurer(
        "tryg_forsikring", "Tryg Forsikring A/S",
        ["Strandvejen 210, 2900 Hellerup", "Tlf. 70 11 20 20  ·  erhverv@tryg.example"],
        "Tryg Forsikring A/S  ·  CVR 99 88 77 66  ·  Strandvejen 210, 2900 Hellerup  ·  tryg.example",
        "erhverv@tryg.example", (0.05, 0.36, 0.45),
        ["Vesterhavets Byggeselskab A/S", "Att.: Økonomi", "Havnegade 12", "6700 Esbjerg", "CVR 34 56 78 12"],
        "880-41522", "Nordvind Assurance Partners A/S", date(2026, 11, 16), "DKK", danish(),
        "Tryg Erhvervsbetingelser nr. 7120 (01.2027)",
        [
            ("Skade", "Anmeld skader hurtigst muligt på tryg.example/skade eller på tlf. 70 11 20 20. Ved "
                      "tyveri og hærværk skal skaden også anmeldes til politiet."),
            ("Opsigelse", "Forsikringen kan opsiges skriftligt med 1 måneds varsel til hovedforfald. Efter en "
                          "skade kan både du og vi opsige forsikringen med 14 dages varsel."),
            ("Klager", "Er du utilfreds, så kontakt din forsikringsmægler eller vores klageansvarlige. Du kan "
                       "også klage til Ankenævnet for Forsikring."),
            ("Persondata", "Vi behandler oplysninger om dig efter databeskyttelsesforordningen. Læs mere på "
                           "tryg.example/persondata."),
        ],
        "Mette Kjær", "Erhverv Underwriting, Esbjerg",
        [
            Policy("40-118-0233", "Bygningsforsikring, erhverv", "commercial property: building",
                   "Havnegade 12, 6700 Esbjerg (lager og kontor, 1.850 m²)",
                   [("Forsikringssted", "Havnegade 12, 6700 Esbjerg"), ("Matrikel", "12a Esbjerg Bygrunde"),
                    ("Anvendelse", "Lager og kontor"), ("Bebygget areal (BBR)", "1.850 m², heraf kontor 420 m²"),
                    ("Opført / konstruktion", "1987, murværk, tag af stålplader"),
                    ("Sikring", "Automatisk brandalarm (AIA) til vagtcentral")],
                   [("Brand, lynnedslag og eksplosion", 42_000_000.0, 10_000.0),
                    ("Storm og skypumpe", "Inkluderet", 10_000.0),
                    ("Vandskade fra rør og installationer", "Inkluderet", 10_000.0),
                    ("Indbrud og hærværk", "Inkluderet", 10_000.0),
                    ("Glas og sanitet", "Inkluderet", 10_000.0)],
                   ["Krig, terror og atomskade", "Slid og gradvis forringelse",
                    "Oversvømmelse fra hav og vandløb"],
                   38450.0, 42_000_000.0, 10_000.0, ("Skadesforsikringsafgift 1,1 %", 422.95)),
            Policy("40-118-0234", "Løsøreforsikring", "commercial property: contents",
                   "Driftsinventar og varelager, Havnegade 12",
                   [("Forsikringssted", "Havnegade 12, 6700 Esbjerg"),
                    ("Driftsinventar", "Maskiner, værktøj og kontorinventar, 4.000.000,00 kr."),
                    ("Varelager", "Byggematerialer, gennemsnitligt 5.500.000,00 kr."),
                    ("Opgørelse", "Genanskaffelsespris")],
                   [("Brand", 9_500_000.0, 10_000.0), ("Tyveri og indbrud", "Inkluderet", 10_000.0),
                    ("Vandskade", "Inkluderet", 10_000.0), ("Elskade på maskiner", "Inkluderet", 10_000.0)],
                   ["Svind og manko", "Penge og værdipapirer", "Varer udendørs uden for aflåst indhegning"],
                   12980.0, 9_500_000.0, 10_000.0, ("Skadesforsikringsafgift 1,1 %", 142.78)),
            Policy("51-220-7781", "Motorkøretøj, varebil", "motor: van", "Ford Transit, reg. AB 12 345",
                   motor("AB 12 345", "Ford Transit 350 L3H2, 2.0 EcoBlue", "WF0XXXTTGXKA12345", 2022, "3.500 kg"),
                   motor_rows(5_000.0), motor_excl, 9640.0, None, 5_000.0, ("Afgift af motorforsikring", 404.88)),
            Policy("51-220-7782", "Motorkøretøj, varebil", "motor: van", "Mercedes Sprinter, reg. CD 67 890",
                   motor("CD 67 890", "Mercedes-Benz Sprinter 316 CDI", "WDB9066331S998877", 2021, "3.500 kg"),
                   motor_rows(5_000.0), motor_excl, 10215.0, None, 5_000.0, ("Afgift af motorforsikring", 429.03)),
            Policy("51-220-7783", "Motorkøretøj, personbil", "motor: car", "Toyota Corolla, reg. EF 24 680",
                   motor("EF 24 680", "Toyota Corolla Touring Sports 1.8 Hybrid", "SB1Z93BE10E112233", 2023,
                         "1.790 kg"),
                   motor_rows(3_000.0), motor_excl, 6380.0, None, 3_000.0, ("Afgift af motorforsikring", 267.96)),
            Policy("62-004-1129", "Erhvervs- og produktansvar", "liability",
                   "Bygge- og anlægsvirksomhed, omsætning 48 mio. kr.",
                   [("Virksomhed", "Bygge- og anlægsentreprenør (branchekode 412000)"),
                    ("Årlig omsætning", "48.000.000 kr."), ("Antal ansatte", "42")],
                   [("Erhvervsansvar, person- og tingskade", 10_000_000.0, 5_000.0),
                    ("Produktansvar, pr. forsikringsår", 10_000_000.0, 5_000.0)],
                   ["Skade på ting, som sikrede har til bearbejdning eller reparation",
                    "Bøder og erstatning af pønal karakter", "Forurening, der ikke er pludselig og uforudset"],
                   21700.0, 10_000_000.0, 5_000.0, ("Skadesforsikringsafgift 1,1 %", 238.70),
                   clauses=["Klausul 14 - individuelt aftalt: Forsikringen dækker kontraktuelt ansvar ud over "
                            "dansk rets almindelige regler for erstatning op til 2.000.000,00 kr. pr. skade, når "
                            "ansvaret følger af AB 18 med tillæg aftalt med bygherren."],
                   issues=["Klausul 14 (kontraktuelt ansvar) is not a standard clause"]),
            Policy("70-310-0045", "Arbejdsskadeforsikring", "workers' compensation", "42 ansatte, bygge og anlæg",
                   [("Branche", "Opførelse af bygninger (412000)"),
                    ("Antal ansatte", "42, heraf 31 timelønnede"), ("Årlig lønsum", "21.400.000 kr.")],
                   [("Lovpligtig arbejdsskadeforsikring", "Ifølge lov om arbejdsskadesikring", "Ingen"),
                    ("Erhvervssygdomme", "Ifølge lov om arbejdsskadesikring", "Ingen")],
                   ["Skader forvoldt med forsæt", "Ansatte udstationeret uden for Danmark i mere end 12 måneder"],
                   31920.0, None, 0.0),
        ],
    )


def lansforsakringar() -> Insurer:
    truck_excl = ["Skada när föraren var påverkad av alkohol eller droger", "Tävling och övningskörning på bana",
                  "Maskinskada och slitage"]
    vehicle = lambda reg, model, year, weight, use: [  # noqa: E731
        ("Fordon", model), ("Registreringsnummer", reg), ("Årsmodell / totalvikt", f"{year} / {weight}"),
        ("Användning", use)]
    vehicle_rows = lambda deductible: [  # noqa: E731
        ("Trafikförsäkring", "Enligt trafikskadelagen", None),
        ("Vagnskadeförsäkring", "Marknadsvärde", deductible),
        ("Stöld och inbrott", "Marknadsvärde", deductible),
    ]
    return Insurer(
        "lansforsakringar", "Länsförsäkringar AB",
        ["Kungsgatan 44, 111 35 Stockholm", "Tel. 0771-666 000  ·  foretag@lansforsakringar.example"],
        "Länsförsäkringar AB  ·  Org.nr 516400-0000  ·  Kungsgatan 44, 111 35 Stockholm  ·  lansforsakringar.example",
        "foretag@lansforsakringar.example", (0.42, 0.22, 0.52),
        ["Lindqvist Logistik AB", "Hamnvägen 7", "417 64 Göteborg", "Org.nr 556789-1234"],
        "7731-0092", "Nordvind Assurance Partners AB", date(2026, 11, 10), "SEK", swedish(),
        "Länsförsäkringars Företagsvillkor FT 2027:1",
        [
            ("Skadeanmälan", "Anmäl skada så snart som möjligt på lansforsakringar.example/skada eller på "
                             "telefon 0771-666 000. Stöld och skadegörelse ska även polisanmälas."),
            ("Uppsägning", "Försäkringen kan sägas upp till huvudförfallodagen. Vid ändrade förhållanden i "
                           "verksamheten ska ni meddela oss eller er försäkringsmäklare."),
            ("Om du inte är nöjd", "Kontakta i första hand din försäkringsmäklare eller vår klagomålsansvarige. "
                                   "Du kan också vända dig till Allmänna reklamationsnämnden."),
            ("Personuppgifter", "Vi behandlar personuppgifter enligt dataskyddsförordningen. Läs mer på "
                                "lansforsakringar.example/personuppgifter."),
        ],
        "Johan Ekström", "Företagsförsäkring, Göteborg",
        [
            Policy("FAS-339201", "Fastighetsförsäkring", "commercial property: building",
                   "Terminalbyggnad, Hamnvägen 7, Göteborg",
                   [("Fastighet", "Göteborg Hamnen 4:12, Hamnvägen 7"),
                    ("Byggnad", "Terminal- och lagerbyggnad, 6 400 m²"),
                    ("Byggår / stomme", "2004, stålstomme, plåtfasad"),
                    ("Skydd", "Automatiskt brandlarm och sprinkler")],
                   [("Brand", 85_000_000.0, 25_000.0), ("Storm", "Ingår", 25_000.0),
                    ("Vattenskada", "Ingår", 25_000.0), ("Inbrott och skadegörelse", "Ingår", 25_000.0)],
                   ["Krig och terrorism", "Förslitning och bristfälligt underhåll", "Sättningar i mark"],
                   64300.0, 85_000_000.0, 25_000.0),
            Policy("FOR-118450", "Fordonsförsäkring, lastbil", "motor: truck", "Volvo FH 500, ABC 123",
                   vehicle("ABC 123", "Volvo FH 500 4x2 dragbil", 2021, "19 000 kg",
                           "Godstransport i yrkesmässig trafik"),
                   vehicle_rows(10_000.0), truck_excl, 28750.0, None, 10_000.0,
                   ("Trafikförsäkringsskatt", 3190.0)),
            Policy("FOR-118451", "Fordonsförsäkring, lastbil", "motor: truck", "Scania R 450, DEF 456",
                   vehicle("DEF 456", "Scania R 450 A4x2NA", 2020, "18 000 kg", "Godstransport i yrkesmässig trafik"),
                   vehicle_rows(10_000.0), truck_excl, 27980.0, None, 10_000.0,
                   ("Trafikförsäkringsskatt", 3104.0)),
            Policy("FOR-118452", "Fordonsförsäkring, personbil", "motor: car", "Volvo XC60, GHI 789",
                   vehicle("GHI 789", "Volvo XC60 B5 AWD", 2023, "2 450 kg", "Tjänstebil"),
                   vehicle_rows(5_000.0), truck_excl[:2], 8420.0, None, 5_000.0,
                   ("Trafikförsäkringsskatt", 1056.0)),
            Policy("TRA-002214", "Transportförsäkring, gods", "cargo",
                   "Varor under transport, max 2 MSEK per transport",
                   [("Verksamhet", "Godstransport med egna fordon"), ("Geografiskt område", "Norden"),
                    ("Varuslag", "Styckegods och pallgods, ej kyl- eller värdegods"),
                    ("Högsta belopp per transport", "2 000 000,00 SEK")],
                   [("Allriskförsäkring för gods", 2_000_000.0, 15_000.0),
                    ("Stöld av gods ur låst fordon", "Ingår", 15_000.0),
                    ("Trafikolycka", "Ingår", 15_000.0)],
                   ["Bristfällig förpackning", "Försening och marknadsförlust", "Kyl- och värdegods"],
                   19600.0, 2_000_000.0, 15_000.0),
            Policy("ANS-774410", "Verksamhets- och produktansvar", "liability", "Logistik och lagerhållning",
                   [("Verksamhet", "Logistik, lagerhållning och tredjepartslogistik"),
                    ("Omsättning", "94 MSEK"), ("Antal anställda", "38")],
                   [("Verksamhetsansvar", 20_000_000.0, 15_000.0),
                    ("Produktansvar, per försäkringsår", 20_000_000.0, 15_000.0)],
                   ["Avtalsansvar utöver gällande rätt", "Ren förmögenhetsskada", "Förorening som inte är plötslig"],
                   14250.0, 20_000_000.0, 15_000.0),
            # AVB-339201 (business interruption) is billed on HIRO's invoice but has no policy
            # here: it is never stored in HIPPO.
        ],
    )


def aviva() -> Insurer:
    property_excl = ["Wear and tear, gradual deterioration and faulty workmanship",
                     "Unoccupancy for more than 60 consecutive days", "War, terrorism and nuclear risks"]
    return Insurer(
        "aviva_insurance", "Aviva Insurance Limited",
        ["88 Fenwick Street, London EC3M 5DD", "commercial@aviva.example"],
        "Aviva Insurance Limited  ·  Registered in England No. 09441872  ·  88 Fenwick Street, London EC3M 5DD",
        "commercial@aviva.example", (0.55, 0.12, 0.18),
        ["Ashcombe Hotels Ltd", "Finance Department", "The Old Maltings", "Bath BA1 2QF", "Company No. 07788123"],
        "AH-20417", "Nordvind Assurance Partners Ltd", date(2026, 11, 25), "GBP", english(),
        "the Aviva Commercial Combined policy wording (ref. CC-2027-01)",
        [
            ("Making a claim", "Contact your broker or call our claims line on 0800 000 0000, 24 hours a day. "
                               "Report theft and malicious damage to the police."),
            ("Cancelling", "You may cancel this policy at any time by telling your broker. We will refund any "
                           "premium for the unexpired period, less any claim paid."),
            ("Complaints", "If you are unhappy, please contact your broker or our complaints team. You may be "
                           "able to refer your complaint to the Financial Ombudsman Service."),
            ("Your data", "We use your personal information to provide this policy and handle claims. See "
                          "aviva.example/privacy for how we use and protect it."),
        ],
        "Rachel Hughes", "Commercial Underwriting, Bristol",
        [
            Policy("PRP-55871-01", "Property: Buildings", "commercial property: building",
                   "The Old Maltings Hotel, Bath BA1 2QF",
                   [("Premises", "The Old Maltings Hotel, Bath BA1 2QF"),
                    ("Description", "Grade II listed hotel, 42 bedrooms, restaurant and bar"),
                    ("Construction", "Bath stone walls, slate roof, built 1874"),
                    ("Protections", "Monitored fire alarm; intruder alarm (NSI Gold)"),
                    ("Basis of settlement", "Reinstatement")],
                   [("Fire, lightning and explosion", 14_500_000.0, 2_500.0),
                    ("Storm and flood", "Included", 2_500.0),
                    ("Escape of water", "Included", 2_500.0), ("Theft", "Included", 2_500.0)],
                   property_excl, 18400.0, 14_500_000.0, 2_500.0, ("Insurance Premium Tax at 12%", 2208.0)),
            Policy("PRP-55871-02", "Property: Buildings", "commercial property: building",
                   "Ashcombe Lodge, Wells BA5 1TB",
                   [("Premises", "Ashcombe Lodge, Wells BA5 1TB"),
                    ("Description", "Guest house, 14 bedrooms"),
                    ("Construction", "Brick walls, tiled roof, built 1962"),
                    ("Protections", "Monitored fire alarm"), ("Basis of settlement", "Reinstatement")],
                   [("Fire, lightning and explosion", 6_200_000.0, 2_500.0),
                    ("Storm and flood", "Included", 2_500.0),
                    ("Escape of water", "Included", 2_500.0), ("Theft", "Included", 2_500.0)],
                   property_excl, 9850.0, 6_200_000.0, 2_500.0, ("Insurance Premium Tax at 12%", 1182.0)),
            Policy("PRP-55871-03", "Contents and Stock", "commercial property: contents",
                   "Both sites: furniture, linen, bar stock",
                   [("Premises", "The Old Maltings Hotel, Bath and Ashcombe Lodge, Wells"),
                    ("Contents", "Furniture, fixtures, fittings and linen: GBP 1,600,000"),
                    ("Stock", "Food, wines, spirits and tobacco: GBP 200,000")],
                   [("Fire and theft", 1_800_000.0, 1_000.0), ("Accidental damage", "Included", 1_000.0),
                    ("Deterioration of refrigerated stock", 25_000.0, 1_000.0)],
                   ["Money and valuables (see the money section)", "Gradual deterioration",
                    "Theft from unattended vehicles"],
                   6120.0, 1_800_000.0, 1_000.0, ("Insurance Premium Tax at 12%", 734.4)),
            Policy("BIN-55871-04", "Business Interruption", "business interruption",
                   "Gross profit, 24-month indemnity period",
                   [("Business", "Hotels, restaurants and bars at both premises"),
                    ("Basis of cover", "Gross profit"), ("Indemnity period", "24 months"),
                    ("Estimated annual gross profit", "GBP 4,000,000")],
                   [("Loss of gross profit", 4_000_000.0, "Nil"),
                    ("Increased cost of working", "Included", "Nil")],
                   ["Disease, epidemic and pandemic", "Loss caused by failure of the public utilities supply"],
                   7300.0, 4_000_000.0, 0.0, ("Insurance Premium Tax at 12%", 876.0)),
            Policy("LIA-55871-05", "Employers' and Public Liability", "liability", "EL 10m / PL 5m, 64 employees",
                   [("Business", "Hotel, restaurant and bar operators"), ("Employees", "64"),
                    ("Annual turnover", "GBP 6,200,000")],
                   [("Employers' liability", 10_000_000.0, "Nil"),
                    ("Public liability, any one event", 5_000_000.0, 250.0),
                    ("Products liability, in the aggregate", 5_000_000.0, 250.0)],
                   ["Professional advice and treatment", "Gradual pollution", "Liability assumed under contract"],
                   5980.0, 10_000_000.0, 250.0, ("Insurance Premium Tax at 12%", 717.6)),
            Policy("MOT-55871-06", "Motor Fleet", "motor fleet", "3 vehicles: minibus and 2 vans",
                   [("Vehicle 1", "Ford Transit 17-seat minibus, WM70 KDA"),
                    ("Vehicle 2", "Ford Transit Custom van, KX71 HBN"),
                    ("Vehicle 3", "Vauxhall Vivaro van, LR22 PXU"),
                    ("Use", "Social, domestic and pleasure, business use and carriage of guests"),
                    ("Drivers", "Any driver aged 25 to 75 with a full UK licence")],
                   [("Comprehensive", "Market value", 500.0), ("Windscreen", "Included", "Nil"),
                    ("Breakdown recovery", "Included", "Nil")],
                   ["Racing, rallies and track days", "Drivers not permitted by the certificate",
                    "Mechanical and electrical breakdown"],
                   8640.0, None, 500.0, ("Insurance Premium Tax at 12%", 1036.8)),
            Policy("CYB-55871-07", "Cyber Liability", "cyber", "Booking systems and guest data, limit 1m",
                   [("Systems", "Online booking engine, property management system and guest Wi-Fi"),
                    ("Records held", "About 85,000 guest records"), ("Retroactive date", "1 January 2025"),
                    ("Waiting period", "12 hours (business interruption)")],
                   [("Data breach response costs", 1_000_000.0, 2_500.0),
                    ("Business interruption following a cyber event", 250_000.0, 2_500.0),
                    ("Cyber extortion", 250_000.0, 2_500.0),
                    ("Third-party privacy liability", 1_000_000.0, 2_500.0)],
                   ["Infrastructure failure (power, internet, telecoms)", "Unencrypted portable devices",
                    "Fines that are not insurable by law"],
                   2150.0,  # the invoice bills 2,450.00
                   1_000_000.0, 2_500.0, ("Insurance Premium Tax at 12%", 258.0)),
        ],
    )


# ---------------------------------------------------------------- the document

def amount(lang: Language, value: Amount) -> str:
    if value is None:
        return "-"
    if isinstance(value, str):
        return value
    return f"{lang.currency_word} {lang.money(value)}" if lang.currency_before else f"{lang.money(value)} {lang.currency_word}"


def render_policy(ins: Insurer, p: Policy, style: PageStyle | None = None) -> bytes:
    """The policy document (PDF bytes): schedule, conditions and small print."""
    lang, style = ins.language, style or PageStyle()
    start, end = ins.period
    doc = pymupdf.open()
    w = Writer(doc, style, ins.color, f"{ins.name}  ·  {lang.title.title()} {p.number}  ·  {ins.holder[0]}")
    w.new_page()
    letterhead(w, ins.name, ins.letterhead, lang.title, p.description)

    address_and_facts(w, lang.holder, ins.holder, [
        (lang.number, p.number),
        (lang.customer_no, ins.customer_no),
        (lang.issued, lang.day(ins.issued)),
        (lang.reason, lang.reason_new),
        (lang.broker, ins.broker),
    ])
    w.facts([
        (lang.period, lang.period_text.format(start=lang.day(start), end=lang.day(end))),
        (lang.main_due, lang.main_due_text),
        (lang.payment, lang.payment_text),
    ])

    w.heading(lang.risk)
    w.facts(p.details)

    w.heading(lang.cover)
    w.table(list(lang.cover_header), [[name, amount(lang, s), amount(lang, d)] for name, s, d in p.rows],
            [235, 150, 110], right={1, 2})

    w.heading(lang.premium)
    tax_label, tax = p.tax or (lang.tax_free, 0.0)
    w.table(list(lang.premium_header), [
        [lang.premium_row, amount(lang, p.premium)],
        [tax_label, amount(lang, tax)],
        [lang.total_row, amount(lang, round(p.premium + tax, 2))],
    ], [345, 150], right={1}, bold_last=True)
    w.paragraph(lang.premium_note, 7.8, style.grey)

    w.heading(lang.exclusions)
    w.paragraph(lang.exclusions_intro, 8.6)
    w.bullets(p.exclusions)
    if p.clauses:
        w.heading(lang.clauses)
        for clause in p.clauses:
            w.paragraph(clause, 8.8)

    w.heading(lang.terms)
    w.paragraph(lang.terms_text.format(terms=ins.terms), 8.6)

    w.heading(lang.info)
    for head, text in ins.info:
        w.paragraph(head, 8.4, bold=True, gap=0, keep=24)
        w.paragraph(text, 8.2, style.grey)

    signature(w, lang.greeting, ins.name, ins.unit, ins.signer)
    w.footers(ins.footer, lambda n, total: lang.page.format(n=n, total=total),
              f"{lang.sample}  {p.number}/{ins.issued:%Y%m%d}")
    doc.set_metadata({"title": f"{lang.title.title()} {p.number}", "author": ins.name,
                      "subject": f"{p.description} - {ins.holder[0]}", "creator": "Policy administration",
                      "producer": "Policy administration"})
    data = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return data


def spec_for(ins: Insurer, p: Policy) -> PolicySpec:
    start, end = ins.period
    return PolicySpec(
        insurer=ins,
        policy=p,
        folder=ins.folder,
        filename=f"policy_{p.number}.pdf",
        title=f"{ins.language.title.title()} {p.number}",
        expected={
            "insurer": ins.name, "policyholder": ins.holder[0], "policy_number": p.number,
            "line_of_business": p.line_of_business, "period_start": start.isoformat(),
            "period_end": end.isoformat(), "currency": ins.currency, "sum_insured": p.sum_insured,
            "deductible": p.deductible, "premium": p.premium, "complete": True,
        },
        cover={"coverage_lines": [r[0] for r in p.rows], "exclusions": list(p.exclusions), "issues": list(p.issues)},
    )


def policy_specs() -> list[PolicySpec]:
    return [spec_for(ins, p) for ins in insurers() for p in ins.policies]


def policy_pdf(spec: PolicySpec) -> bytes:
    return render_policy(spec.insurer, spec.policy)


def make_policies(data_dir: Path, specs: list[PolicySpec] | None = None, json_only: bool = False) -> list[Path]:
    """The sample policies plus their answer files. ``json_only``: write only the answer
    files (keeps existing PDFs, and so their cache keys)."""
    written = []
    for s in specs or policy_specs():
        pdf = data_dir / s.folder / s.filename
        if not json_only:
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(policy_pdf(s))
            written.append(pdf)
        written.append(write_expected(pdf, s.expected))
    return written


# ---------------------------------------------------------------- bulk policies for tests

def simple_pdf(title: str, lines: list[str]) -> bytes:
    """One plain page: '## ...' lines as bold headings."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = 64
    for line in lines:
        bold = line.startswith("## ")
        page.insert_text((60, y), line[3:] if bold else line, fontsize=11 if bold else 10,
                         fontname="helvetica-bold" if bold else "helv")
        y += 18 if bold else 15
    doc.set_metadata({"title": title})
    data = doc.tobytes(garbage=4, deflate=True)
    doc.close()
    return data


def make_bulk(data_dir: Path, n: int, company: str = "bulk_co") -> list[Path]:
    """n distinct plain policies (distinct bytes, so distinct cache keys), with answer files."""
    paths = []
    holder = f"{company.replace('_', ' ').title()} Ltd"
    for i in range(n):
        premium = 1000.0 + i * 10
        start, end = f"2027-{1 + i % 12:02d}-01", f"2028-{1 + i % 12:02d}-01"
        lines = ["Bulk Insurance Ltd", f"## POLICY SCHEDULE {i:04d}", f"Policy number: B-{i:04d}",
                 f"Policyholder: {holder}", f"Period of insurance: {start} to {end}",
                 "Limit of indemnity: EUR 1,000,000.00", "Excess: EUR 1,000.00", f"Annual premium: EUR {premium:,.2f}"]
        pdf = data_dir / company / f"policy_{i:04d}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(simple_pdf(f"Policy schedule {i:04d}", lines))
        write_expected(pdf, {
            "insurer": "Bulk Insurance Ltd", "policyholder": holder, "policy_number": f"B-{i:04d}",
            "line_of_business": "liability", "period_start": start, "period_end": end, "currency": "EUR",
            "sum_insured": 1000000.0, "deductible": 1000.0, "premium": premium, "complete": True,
        })
        paths.append(pdf)
    return paths
