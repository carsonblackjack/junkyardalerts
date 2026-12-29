"""Which shape a car gets in the yard picture, so a pickup looks like a pickup.
web/static/site/cars.js has a drawing for each one.

The yards list only a make and a model, so this goes by the name. Anything
that isn't here is drawn as a sedan. Names are written with no spaces or
dashes. A name covers whatever follows it: SILVERADO is also the "Silverado
1500 Crew Cab", and Lexus's RX is also the "RX300"."""
import re
from collections import Counter

# Names that mean the same thing whoever makes the car.
_ANY_MAKE = {
    "pickup": """
        F100 F150 F250 F350 F450 F550 RANGER COURIER SPORTTRAC EXPLORERSPORTTRAC SILVERADO SIERRA C10 C20 C30 K10 K20 K30
        C1500 C2500 C3500 K1500 K2500 K3500 CK S10 S15 SONOMA COLORADO CANYON AVALANCHE SSR LUV ELCAMINO SYCLONE RAM DAKOTA
        RAMPAGE COMANCHE GLADIATOR TACOMA TUNDRA T100 HILUX FRONTIER TITAN HARDBODY D21 RIDGELINE HOMBRE MARKLT BLACKWOOD
        ESCALADEEXT RAIDER MIGHTYMAX EQUATOR BAJA BRAT PICKUP TRUCK""",
    "van": """
        ECONOLINE CLUBWAGON TRANSIT EXPRESS SAVANA ASTRO CHEVYVAN SPORTVAN VANDURA RALLY RAMVAN RAMWAGON SPRINTER PROMASTER
        NV CITYEXPRESS METRIS EUROVAN VANAGON TRANSPORTER MICROBUS BUS VAN""",
    "minivan": """
        CARAVAN VOYAGER TOWNCOUNTRY TOWNANDCOUNTRY ODYSSEY SIENNA PREVIA WINDSTAR FREESTAR AEROSTAR VENTURE UPLANDER
        LUMINAAPV APV TRANSPORT MONTANA SILHOUETTE RELAY TERRAZA SEDONA CARNIVAL ENTOURAGE QUEST VILLAGER MONTEREY MPV ROUTAN
        AXXESS MINIVAN""",
    "suv": """
        EXPLORER EXPEDITION EXCURSION BRONCO MOUNTAINEER NAVIGATOR AVIATOR TAHOE SUBURBAN YUKON ESCALADE BLAZER S10BLAZER
        TRAILBLAZER ENVOY JIMMY S15JIMMY TYPHOON BRAVADA RAINIER ASCENDER DURANGO ASPEN NITRO CHEROKEE COMMANDER LIBERTY PATRIOT
        WAGONEER 4RUNNER LANDCRUISER FJCRUISER SEQUOIA PATHFINDER ARMADA XTERRA MONTERO TROOPER RODEO AXIOM AMIGO PASSPORT PILOT
        ELEMENT DISCOVERY RANGEROVER DEFENDER FREELANDER SORENTO BORREGO XL7 TRAVELALL""",
    "crossover": """
        ESCAPE MARINER TRIBUTE EDGE EQUINOX TERRAIN TORRENT VUE CAPTIVA TRAX ENCORE ENVISION ENCLAVE ACADIA TRAVERSE OUTLOOK
        RENDEZVOUS AZTEK JOURNEY COMPASS RENEGADE PACIFICA NAUTILUS CORSAIR CRV HRV CROSSTOUR RAV4 HIGHLANDER VENZA CHR COROLLACROSS ROGUE MURANO JUKE
        KICKS TUCSON SANTAFE VERACRUZ KONA PALISADE SPORTAGE TELLURIDE SELTOS OUTLANDER ENDEAVOR FORESTER TRIBECA
        CROSSTREK ASCENT TIGUAN TOUAREG ATLAS TAOS CAYENNE MACAN GRANDVITARA VITARA SX4 ECOSPORT RONDO""",
    "jeep": "WRANGLER CJ SAMURAI SIDEKICK TRACKER SCOUT THING",
    "wagon": "OUTBACK FREESTYLE TAURUSX FLEX MAGNUM ALLROAD ELANTRATOURING EAGLE WAGON SPORTWAGEN SPORTWAGON",
    "hatch": """
        GOLF GTI RABBIT FIT YARIS VERSA NOTE FIESTA SPARK SONIC AVEO METRO FIREFLY SWIFT PRIUS INSIGHT LEAF BOLT VOLT COOPER
        CLUBMAN COUNTRYMAN FORTWO SOUL NIRO CALIBER MATRIX VIBE PTCRUISER HHR CMAX MIRAGE FESTIVA ASPIRE JUSTY RENO PROTEGE5
        VELOSTER ELANTRAGT ASTRA CHEVETTE OMNI HORIZON GREMLIN PACER HATCHBACK""",
    "coupe": """
        MUSTANG PROBE THUNDERBIRD COUGAR ZX2 ESCORTZX2 CAMARO CORVETTE MONTECARLO BERETTA FIREBIRD TRANSAM GTO FIERO SUNFIRE
        SOLSTICE SKY RIVIERA REATTA ELDORADO XLR ALLANTE CHALLENGER DAYTONA STEALTH VIPER CROSSFIRE PROWLER LASER TALON ECLIPSE 3000GT
        STARION CELICA SUPRA MR2 PASEO SOLARA CAMRYSOLARA TC FRS BRZ SVX 240SX 200SX 240Z 260Z 280Z 280ZX 300ZX 350Z 370Z
        PRELUDE S2000 DELSOL CIVICDELSOL CRX CRZ INTEGRA RSX NSX TIBURON GENESISCOUPE RX7 RX8 MIATA MX3 MX5 MX6 BOXSTER CAYMAN
        CORRADO SCIROCCO KARMANNGHIA EOS STORM JAVELIN CABRIO CABRIOLET C70 P1800 XK XJS ROADSTER COUPE CONVERTIBLE""",
    "beetle": "BEETLE BUG",
    "fullsize": """
        CROWNVICTORIA LTD FAIRLANE GALAXIE GRANDMARQUIS MARQUIS MARAUDER TOWNCAR CONTINENTAL DEVILLE SEVILLE FLEETWOOD
        BROUGHAM DTS STS LESABRE PARKAVENUE ROADMASTER ELECTRA LUCERNE CENTURY CAPRICE IMPALA BELAIR BONNEVILLE CATALINA
        PARISIENNE DELTA88 EIGHTYEIGHT NINETYEIGHT CUTLASS REGENCY NEWYORKER FIFTHAVENUE CONCORDE LHS 300M INTREPID DYNASTY
        DIPLOMAT AVALON""",
}

# Names that mean something else, or nothing, for other makes.
_ONE_MAKE = {
    "ACURA": {"crossover": "MDX RDX ZDX", "suv": "SLX", "coupe": "CL"},
    "AUDI": {"crossover": "Q", "coupe": "TT R", "wagon": "A4AVANT A6AVANT", "hatch": "A3"},
    "BMW": {"crossover": "X", "coupe": "Z", "hatch": "I3"},
    "CADILLAC": {"crossover": "SRX XT"},
    "CHEVROLET": {"van": "G10 G20 G30 BEAUVILLE"},
    "CHRYSLER": {"fullsize": "300"},
    "DODGE": {"van": "B150 B250 B350 B1500 B2500 B3500", "pickup": "D W 1500 2500 3500", "minivan": "GRANDCARAVAN"},
    "FIAT": {"hatch": "500", "coupe": "124"},
    "FORD": {"van": "E"},
    "GMC": {"van": "SAFARI G"},
    "HUMMER": {"suv": "H HUMMER"},
    "INFINITI": {"suv": "QX4 QX56 QX80", "crossover": "QX EX FX JX", "fullsize": "Q45"},
    "INTERNATIONAL": {"pickup": "1000 1100 1200"},
    "ISUZU": {"pickup": "I"},
    "JAGUAR": {"crossover": "FPACE EPACE", "coupe": "FTYPE", "fullsize": "XJ"},
    "JEEP": {"pickup": "J"},
    "LAND ROVER": {"suv": "LR", "crossover": "EVOQUE LR2"},
    "LEXUS": {"suv": "GX LX", "crossover": "RX NX UX", "coupe": "SC LC RC", "hatch": "CT"},
    "LINCOLN": {"crossover": "MKC MKT MKX", "coupe": "MARKVII MARKVIII"},
    "MAZDA": {"pickup": "B", "crossover": "CX", "minivan": "5", "hatch": "2"},
    "MERCEDES-BENZ": {"suv": "G GL GLS ML M", "crossover": "GLA GLB GLC GLE GLK R", "coupe": "CL CLK SL SLC SLK", "fullsize": "S"},
    "MG": {"coupe": "MGA MGB MGC B GT MIDGET"},
    "NISSAN": {"pickup": "720", "coupe": "NX", "hatch": "PULSAR"},
    "OLDSMOBILE": {"fullsize": "88 98"},
    "PONTIAC": {"minivan": "TRANSSPORT"},
    "PORSCHE": {"coupe": "911 914 924 928 944 968"},
    "RAM": {"pickup": "1500 2500 3500 4500 5500"},
    "SAAB": {"suv": "97X"},
    "SCION": {"hatch": "XA XB XD IQ IM"},
    "SMART": {"hatch": "CAR"},
    "SUBARU": {"coupe": "XT"},
    "TESLA": {"crossover": "MODELX MODELY"},
    "TOYOTA": {"coupe": "86"},
    "VOLVO": {"crossover": "XC", "wagon": "V XC70 240 740 940 850", "hatch": "C30"},
}


def _by_name(names_by_shape):
    return {name: shape for shape, names in names_by_shape.items() for name in names.split()}


_ANY_MAKE = _by_name(_ANY_MAKE)
_ONE_MAKE = {make: _by_name(names) for make, names in _ONE_MAKE.items()}


def count_shapes(cars):
    """{"sedan": 3030, "pickup": 1116} for [(make, model, how many), ...]."""
    counts = Counter()
    for make, model, count in cars:
        counts[car_shape(make, model)] += count
    return counts


def shapes_text(cars):
    """The same as "sedan 3030, pickup 1116", which is how the yard picture takes it."""
    return ", ".join(f"{shape} {count}" for shape, count in count_shapes(cars).most_common())


def car_shape(make, model):
    """"pickup" for a Ford F-150, "sedan" for anything we don't know."""
    make = make.strip().upper()
    words = re.findall(r"[A-Z]+|\d+", model.upper())   # "F-150" and "F150" are both F, 150
    if words and words[0] == make:                     # "Mazda3" is a 3
        words = words[1:]
    # The longest name we know wins, then the last one: a "Ram 1500 Van" is a van.
    for length in range(len(words), 0, -1):
        for start in range(len(words) - length, -1, -1):
            name = "".join(words[start:start + length])
            shape = start == 0 and _ONE_MAKE.get(make, {}).get(name) or _ANY_MAKE.get(name)
            if shape:
                return shape
    return "sedan"
