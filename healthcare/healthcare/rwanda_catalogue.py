"""The facility item catalogue (code, name, group, stock unit, current selling price) and its import.

    bench --site SITE execute healthcare.healthcare.rwanda_catalogue.import_catalogue            (dry run)
    bench --site SITE execute healthcare.healthcare.rwanda_catalogue.import_catalogue --kwargs "{'apply': 1}"

Items that already exist (same item code) are skipped, so it is safe to run again. Medicines get batch
and expiry tracking. Prices of 0 in the list mean "no price yet": no price is created for those.
After the import, selling prices follow the buying price of every delivery (buying price + markup).
"""
import frappe

PRICE_LIST = "Standard Selling"
BATCH_GROUPS = ("Drug",)
NEW_GROUPS = ("Medical Accessories", "Nutrition Products")

# (item code, name, item group, stock unit, current selling price per unit)
CATALOGUE = [
    ('J05AR0202E', 'ABACAVIR/LAMIVUDINE 600/300 MG TAB B/30', 'Drug', 'Nos', 0.0),
    ('N02BA0102E', 'ACETYLSALICYLIC ACID 500MG TABLET', 'Drug', 'Nos', 12.0),
    ('C01CA24010001P', 'ADRENALIN 1MG/ML 1ML AMP INJECTION B/10', 'Drug', 'Nos', 391.2),
    ('200SWAB004', 'ALCOHOL SWABS (PREPAD)', 'Consumable', 'Nos', 0.0),
    ('C08CA0102E', 'AMLODIPINE 10MG TABLET', 'Drug', 'Nos', 21.6),
    ('C08CA0101E', 'AMLODIPINE 5MG TABLET', 'Drug', 'Nos', 18.0),
    ('J01CA0401E', 'AMOXICILLIN 125MG/5ML SYRUP', 'Drug', 'Nos', 876.0),
    ('J01CA0405E', 'AMOXICILLIN 250MG CAPSULE', 'Drug', 'Nos', 47.9556),
    ('J01CA0402E', 'AMOXICILLIN 250MG/5ML SYRUP', 'Drug', 'Nos', 877.2),
    ('J01CA0404E', 'AMOXICILLIN 500MG CAPSULE', 'Drug', 'Nos', 68.4),
    ('J01CA0406E', 'AMOXICILLIN DISPERSIBLE 125 MG TABLET', 'Drug', 'Nos', 0.0),
    ('J01CA0102P', 'AMPICILLIN 1G INJECTION', 'Drug', 'Nos', 323.46),
    ('P01BF0104E', 'ARTEMETHER/LUMEFANTHR 20/120MG TABL(6X4)', 'Drug', 'Nos', 0.0),
    ('P01BE0301P', 'ARTESUNATE 60 MG POWDER INJ WITH SOLVENT', 'Drug', 'Nos', 0.0),
    ('A11GA0102E', 'ASCORBIC ACID 500MG TABLET', 'Drug', 'Nos', 27.6),
    ('J05AR2301E', 'ATAZANAVIR/RITONAVIR 300/100 MG TAB B/30', 'Drug', 'Nos', 0.0),
    ('C07AB0303E', 'ATENOLOL 25MG TABLET', 'Drug', 'Nos', 56.4),
    ('C07AB0301E', 'ATENOLOL 50MG TABLET', 'Drug', 'Nos', 20.4),
    ('200AUTO002', 'AUTOCLAVE TAPE TESTER', 'Consumable', 'Nos', 3636.0),
    ('200BAND001', 'BANDAGE CREPE 10 CM X 4 M', 'Consumable', 'Nos', 484.8),
    ('200SYRI023', 'BD SOLO SHOT MINI AUTODISABLE SYRINGE', 'Laboratory', 'Nos', 0.0),
    ('R03BA0102H', 'BECLOMETASONE 250MCG/DOSES SPRAY', 'Drug', 'Nos', 6087.6),
    ('J01CE0801P', 'BENZATHINE BENZYL PENICILLIN 2.4 MUI INJ', 'Drug', 'Nos', 531.3816),
    ('D07AC0104T', 'BETAMETHASONE VALERATE 0.1% CREAM', 'Drug', 'Nos', 435.6),
    ('200BIOH028', 'BIOWAST PLASTIC BAG AUTOCLAVAB L (32*42)', 'Consumable', 'Nos', 0.0),
    ('200BIOH029', 'BIOWAST PLASTIC BAG AUTOCLAVAB M (25*30)', 'Consumable', 'Nos', 0.0),
    ('200TEST001', 'BLOOD GLUCOSE TEST STRIPS', 'Consumable', 'Nos', 0.0),
    ('400MONI009', 'BP MONITOR DIGITAL UPPER ARM LARGE', 'Medical Accessories', 'Nos', 0.0),
    ('A03BB0101E', 'BUTYLSCOPOLAMINE 10MG TABLET', 'Drug', 'Nos', 42.0096),
    ('A03BB0101P', 'BUTYLSCOPOLAMINE 20MG/ML INJECTION', 'Drug', 'Nos', 265.2),
    ('A12AA0301P', 'CALCIUM GLUCONATE 10% INJECTION', 'Drug', 'Nos', 1602.0),
    ('V07AV0102T', 'CAMPHER 10% OINTMENT 50G', 'Drug', 'Nos', 848.7636),
    ('C09AA0101E', 'CAPTOPRIL 25MG TABLET', 'Drug', 'Nos', 18.0),
    ('N03AF0101E', 'CARBAMAZEPINE 200MG TABLET', 'Drug', 'Nos', 31.2),
    ('200CATG003', 'CATGUT CHROMIC 2-0 PR 1/2 C 38-40MM 76CM', 'Consumable', 'Nos', 299.208),
    ('J01DD0402P', 'CEFTRIAXONE 1G INJECTION', 'Drug', 'Nos', 350.2716),
    ('200CHLO001', 'CHLORHEXIDINE 1.5 + CETRIMIDE 15 (1L)', 'Consumable', 'Nos', 5995.2),
    ('R06AB0401E', 'CHLORPHENIRAMINE 4MG TABLET', 'Drug', 'Nos', 2.4),
    ('R06AB0402E', 'CHLORPHENIRAMINE SYRUP 60 ML', 'Drug', 'Nos', 431.8668),
    ('N05AA0102E', 'CHLORPROMAZINE 100MG TABLET', 'Drug', 'Nos', 28.8),
    ('N05AA0103E', 'CHLORPROMAZINE 25MG TABLET', 'Drug', 'Nos', 19.2),
    ('N05AA0101P', 'CHLORPROMAZINE 25MG/ML INJECTION', 'Drug', 'Nos', 817.2),
    ('A02BA0101E', 'CIMETIDINE 200MG TABLET', 'Drug', 'Nos', 20.4),
    ('J01MA0202E', 'CIPROFLOXACIN 500MG TABLET', 'Drug', 'Nos', 45.6),
    ('G01AF0202V', 'CLOTRIMAZOLE VAGINAL TABLET 100MG', 'Drug', 'Nos', 100.8),
    ('J01CF0201E', 'CLOXACILLIN 125 MG/5ML SYRUP 100 ML', 'Drug', 'Nos', 1008.0),
    ('J01CF0202E', 'CLOXACILLIN 250MG CAPSULE', 'Drug', 'Nos', 43.2),
    ('COLL00020000000001C', 'COLLAR + CALENDAR', 'Consumable', 'Nos', 0.0),
    ('B05BB0201P', 'COMP.SO.LAC B.P(RINGER LACTAT INF)500ML', 'Drug', 'Nos', 917.346),
    ('200COND001', 'CONDOM ADULT 53 MM MALE', 'Consumable', 'Nos', 0.0),
    ('200COTT001', 'COTTON WOOL 500G', 'Consumable', 'Nos', 1574.712),
    ('115NNNN120', 'COVER SLIP 22X22MM', 'Laboratory', 'Nos', 10.8),
    ('S01GX0101T', 'CROMOGLYCATE DISODIUM 2% EYE DROP', 'Drug', 'Nos', 812.4756),
    ('200TUBE009', 'CRYOTUBE 2ML', 'Laboratory', 'Nos', 0.0),
    ('J05AP0703E', 'DACLATA /SOFOSB 60MG/400MG FILM-COAT TAB', 'Drug', 'Nos', 0.0),
    ('120NNNN034', 'DETERMINE HBS AG2 SET', 'Laboratory', 'Nos', 0.0),
    ('120NNNN033', 'DETERMINE HIV EARLY DETECT TEST', 'Laboratory', 'Nos', 0.0),
    ('H02AB0201P', 'DEXAMETHASONE 4MG/ML 1ML INJECTION', 'Drug', 'Nos', 285.6),
    ('P01BF0706E', 'DHAP, FDC,40/320 MG TABLET, 6 TAB/BLIST', 'Drug', 'Nos', 0.0),
    ('N05BA0101E', 'DIAZEPAM 5MG TABLET', 'Drug', 'Nos', 3.6),
    ('N05BA0101P', 'DIAZEPAM 5MG/ML INJECTION', 'Drug', 'Nos', 165.552),
    ('M01AB0501R', 'DICLOFENAC 100MG SUPPOSITORY', 'Drug', 'Nos', 63.6),
    ('M01AB0502P', 'DICLOFENAC 25MG/ML 3ML INJECTION', 'Drug', 'Nos', 70.8),
    ('M01AB0501E', 'DICLOFENAC 50MG TABLET', 'Drug', 'Nos', 4.8924),
    ('J05AR1301E', 'DOLUT/ABA/LAMV(5/60/30)MG DISP TAB B/180', 'Drug', 'Nos', 0.0),
    ('05AX1202E', 'DOLUTEGRAVIR 10MG DISPERSIBLE TAB B/90', 'Drug', 'Nos', 0.0),
    ('J05AJ0302E', 'DOLUTEGRAVIR 50MG TABLET B/90', 'Drug', 'Nos', 0.0),
    ('J01AA0202E', 'DOXYCYCLIN 100MG CAPSULE', 'Drug', 'Nos', 27.6),
    ('TBD0001065', 'DUAL ACTIVE INGREDIENTS RECT-ITNs', 'Consumable', 'Nos', 0.0),
    ('J04AK0202E', 'ETHAMBUTOL 100MG TABLET', 'Drug', 'Nos', 0.0),
    ('G03FA1102E', 'ETHINYLESTR+LEVONORGES150/30 28TAB/CYCLE', 'Drug', 'Nos', 0.0),
    ('G03AC0801P', 'ETONOGESTREL 68MG/ROD IMPLANT+ INSERTER', 'Consumable', 'Nos', 0.0),
    ('EXAM00130000800100C', 'EXAMINATION GLOVES LATEX POWDERED 7.5', 'Consumable', 'Nos', 49049454.0),
    ('FBF Baby', 'FBF Baby', 'Nutrition Products', 'Nos', 0.0),
    ('FBF Mother', 'FBF Mother', 'Nutrition Products', 'Nos', 0.0),
    ('B03AD0103E', 'FERROU SULF 200MG/FOLIC AC 0.4MGTABLET', 'Drug', 'Nos', 0.0),
    ('B03AD0106E', 'FERROUS SULFATE 200MG+FOLIC ACID 0.4MG;', 'Drug', 'Nos', 4.8),
    ('400FOET001', 'FOETOSCOPE', 'Medical Accessories', 'Nos', 12924.0),
    ('200CATH043', 'FOLLEY CATHETER LATEX 2 WAYS CH 16', 'Consumable', 'Nos', 788.4),
    ('200CATH044', 'FOLLEY CATHETER LATEX 2 WAYS CH 18', 'Consumable', 'Nos', 848.4),
    ('200GAUZ026', 'GAUZE ROLL 87.39MX91CM', 'Consumable', 'Nos', 22544.4),
    ('J01GB0305P', 'GENTAMICIN 40MG/1ml in 2ML Vial INJECTION', 'Drug', 'Nos', 144.0),
    ('J01GB0301P', 'GENTAMICIN 40MG/ML INJECTION', 'Drug', 'Nos', 144.0),
    ('A10BB0901E', 'GLICLAZIDE TABLET 60MG', 'Drug', 'Nos', 122.4),
    ('GLUC00010000000001T', 'GLUCOMETER TEST STRIPS FOR SD CODE FREE', 'Consumable', 'Nos', 0.0),
    ('B05BA0301P', 'GLUCOSE 5% ISOTONIC SOLUTION INJ. 500ML', 'Drug', 'Nos', 1855.92),
    ('B05BA0309P', 'GLUCOSE ISOTONIC 5% 500 ML', 'Drug', 'Nos', 1061.1432),
    ('200TEST002', 'GLUCOSE TEST STRIPS CODEFREE', 'Consumable', 'Nos', 0.0),
    ('D01BA0103E', 'GRISEOFULVIN 500MG TABLET', 'Drug', 'Nos', 142.8),
    ('N05AD0105E', 'HALOPERIDOL 5MG TABLET', 'Drug', 'Nos', 7.2),
    ('120NNNN035', 'HIV STAT PAK ESSAY TEST', 'Laboratory', 'Nos', 0.0),
    ('100HUMA003', 'HUMAN-CREATININE LIQUICOLOR 200ML', 'Laboratory', 'Nos', 0.0),
    ('200PAPE002', 'HUMAN-THERMAL PRINTER PAPER', 'Laboratory', 'Nos', 0.0),
    ('C03AA0301E', 'HYDROCHLOROTHIAZIDE 25MG TABLET', 'Drug', 'Nos', 2.4),
    ('D07AA0201T', 'HYDROCORTISONE ACETATE 1% CREAM', 'Drug', 'Nos', 578.4),
    ('H02AB0901E', 'HYDROCORTISONE SODIUM 100MG INJECTION', 'Drug', 'Nos', 720.0),
    ('M01AE0101E', 'IBUPROFEN 100MG/5ML SYRUP 100ML', 'Drug', 'Nos', 494.6004),
    ('M01AE0102E', 'IBUPROFEN 200MG TABLET', 'Drug', 'Nos', 7.2),
    ('Ibuprofen', 'Sp Ibuprofen Sp', 'Drug', 'Nos', 44943.6),
    ('M01AB01010001E', 'INDOMETHACIN 25 MG CAPSULE', 'Drug', 'Nos', 187.2),
    ('M01AB0101E', 'INDOMETHACIN 25MG CAPSULE', 'Drug', 'Nos', 24.0),
    ('G02BA0201P', 'INTRA UTERIN DEVICE (IUD)', 'Consumable', 'Nos', 0.0),
    ('G02BA0202P', 'INTRA UTERINE HORMONAL KIT (MIRENA)', 'Consumable', 'Nos', 0.0),
    ('J04AC01010100E', 'ISONIAZIDE 100 MG TABLET B/100', 'Drug', 'Nos', 0.0),
    ('J05AR2701E', 'LAMIV/TENOF/DOLUTEGRA300/300/50 TAB B/30', 'Drug', 'Nos', 0.0),
    ('J05AR2702E', 'LAMIV/TENOF/DOLUTEGRA300/300/50 TAB B/90', 'Drug', 'Nos', 0.0),
    ('J05AR0102E', 'LAMIVUDINE/ZIDOVUDIN 150/300 MG TAB B/60', 'Drug', 'Nos', 0.0),
    ('LANC00030000000100C', 'LANCETS STERILE UU 200 PCES B/200', 'Consumable', 'Nos', 0.0),
    ('200GLOV008', 'LATEX EXAMINATION GLOVES POWDERED 7.5', 'Consumable', 'Nos', 52.8),
    ('G03AC0306E', 'LEVONORGESTREL (MICROLUT) 0.03MG 35TABS', 'Drug', 'Nos', 0.0),
    ('G03AC0302E', 'LEVONORGESTREL 1.5MG TABLET', 'Drug', 'Nos', 0.0),
    ('G03AC0301P', 'LEVONORGESTREL 75 MG IMPLANT (JADELLE)', 'Consumable', 'Nos', 0.0),
    ('G03AC0301E', 'LEVONORGESTREL EC 0.75 MG TAB (2TABLETS)', 'Drug', 'Nos', 0.0),
    ('N01BB5207P', 'LIDOCAINE 2% INJ.PRESERVATIVE FREE,20ML', 'Drug', 'Nos', 1404.1272),
    ('A12CC0201P', 'MAGNESIUM SULPHATE 50% INJECTION', 'Drug', 'Nos', 0.0),
    ('130MRDT001', 'MALARIA RAPID DIAGNOSTIC Ag P.f/Pan TEST', 'Laboratory', 'Nos', 0.0),
    ('200MCSK001', 'MALE CIRCUMCISION KIT STERILE SINGLE USE', 'Consumable', 'Nos', 0.0),
    ('200MARK004', 'MARKER PEN SUPER FINE BLACK', 'Consumable', 'Nos', 0.0),
    ('P02CA0101E', 'MEBENDAZOLE 100 MG TABLET', 'Drug', 'Nos', 12.0),
    ('P02CA0102E', 'MEBENDAZOLE 100MG/5ML SYRUP 30ML', 'Drug', 'Nos', 552.0),
    ('200TURN001', 'MEDICAL RUBBER TURNIQUET 40CM', 'Consumable', 'Nos', 0.0),
    ('400THER002', 'MEDICAL THERMOMETER DIGITAL', 'Medical Accessories', 'Nos', 2791.2),
    ('G03AC0603P', 'MEDROXY PROGESTERONE ACETAT 150MG INJ IM', 'Drug', 'Nos', 0.0),
    ('G03AC0602P', 'MEDROXYPROG ACET104MG/0.65ML INJ.(SAYANA', 'Drug', 'Nos', 0.0),
    ('A10BA0201E', 'METFORMIN 500MG TABLET', 'Drug', 'Nos', 3.6),
    ('A10BA0202E', 'METFORMIN 850MG TABLET', 'Drug', 'Nos', 34.8),
    ('C02AB0101E', 'METHYLDOPA (LEVOROTATORY) 250MG TABLET', 'Drug', 'Nos', 144.0),
    ('J01XD0104E', 'METRONIDAZOLE 250MG TABLET', 'Drug', 'Nos', 10.8),
    ('J01XD0102E', 'METRONIDAZOLE BENZOATE 125MG/5ML SUSPENSION 100ML', 'Drug', 'Nos', 672.0),
    ('D01AC0201T', 'MICONAZOLE 2% CREAM', 'Drug', 'Nos', 687.1452),
    ('200CUVE001', 'MICROCUVETTE', 'Laboratory', 'Nos', 766.8),
    ('A11AA0101E', 'MICRONUTRIENT POWDER/PAC-30SACH (MNPS)', 'Drug', 'Nos', 0.0),
    ('200SLID001', 'MICROSCOPE SLIDES 75*25*1MM', 'Laboratory', 'Nos', 199.2),
    ('G03XB5101E', 'MIFEPRISTN/MISOPROS 200MG/200MCG B/5TABS', 'Drug', 'Nos', 0.0),
    ('200SACH001', 'MINIGRIP SACHET', 'Consumable', 'Nos', 10.8),
    ('B03AE0401E', 'MULT.MICRONUTRIENT SUPP.(MMS) TABLET', 'Drug', 'Set', 0.0),
    ('A11BA0102E', 'MULTIVITAMIN SYRUP 100ML', 'Drug', 'Nos', 409.2),
    ('A11BA0103E', 'MULTIVITAMIN SYRUP 60ML', 'Drug', 'Nos', 474.0),
    ('A11BA0101E', 'MULTIVITAMIN TABLET', 'Drug', 'Nos', 4.8),
    ('200NEED024', 'NEEDLE VACUTAINER 21G', 'Consumable', 'Nos', 0.0),
    ('J05AG0101E', 'NEVIRAPINE 10MG/ML(50MG/5ML) SUSP. 100ML', 'Drug', 'Nos', 0.0),
    ('C08CA0501E', 'NIFEDIPINE 10MG TABLET RAPID RELEASE', 'Drug', 'Nos', 30.0),
    ('C08CA0504E', 'NIFEDIPINE 20MG EXTENDED-RELEASE TABLET', 'Drug', 'Nos', 17.9988),
    ('J01XE0102E', 'NITROFURANTOIN 100MG TABLET', 'Drug', 'Nos', 36.0),
    ('A07AA0201E', 'NYSTATIN 100 000 UI SUSPENSION 30ML', 'Drug', 'Nos', 1202.4),
    ('A07AA0202E', 'NYSTATIN 500 000 UI TABLET', 'Drug', 'Nos', 111.6),
    ('A07CA01010100E', 'O.R.S SACHET 20.5G B/100', 'Drug', 'Nos', 63.6192),
    ('A02BC0101E', 'OMEPRAZOLE 20MG CAPSULE', 'Drug', 'Nos', 21.6),
    ('A07CA0101E', 'ORAL REHYDRATATION SALTS POWDER 20.5G/L', 'Drug', 'Nos', 110.6256),
    ('A07CA0103E', 'ORAL REHYDRATION SOLUTION SACHET 27.9G/L', 'Drug', 'Nos', 121.2),
    ('ORAQ010002500001T', 'ORAQUICK HIV 1/2 SELF- TEST', 'Consumable', 'Nos', 0.0),
    ('400OTOS001', 'OTOSCOPE', 'Medical Accessories', 'Nos', 0.0),
    ('200MASK025', 'OXYGEN MASK NEONATE', 'Consumable', 'Nos', 769.2),
    ('H01BB0201P', 'OXYTOCIN 10UI INJECTION', 'Drug', 'Nos', 0.0276),
    ('N02BE0103E', 'PARACETAMOL 100 MG TABLET', 'Drug', 'Nos', 4.8),
    ('N02BE0107R', 'PARACETAMOL 125MG SUPPOSITORY', 'Drug', 'Nos', 97.2),
    ('N02BE0106E', 'PARACETAMOL 125MG/5ML SYRUP 100ML', 'Drug', 'Nos', 632.106),
    ('N02BE0102E', 'PARACETAMOL 500MG TABLET', 'Drug', 'Nos', 16.5204),
    ('J01CE0201E', 'PENICILLIN V TABLET 250 MG', 'Drug', 'Nos', 35.6004),
    ('200TAPE005', 'PERFORATED ADHES TAPE ZINC OXIDE 18CMX5M', 'Consumable', 'Nos', 3268.2504),
    ('200PERF002', 'PERFUSION SET UU + NEEDLE G21', 'Consumable', 'Nos', 344.4),
    ('N03AA0202E', 'PHENOBARBITAL 100MG TABLET', 'Drug', 'Nos', 42.0),
    ('N03AA0501E', 'PHENOBARBITAL 50 MG TABLET', 'Drug', 'Nos', 72.0),
    ('B02BA0101P', 'PHYTOMENADIONE 10MG/ML INJECTION', 'Drug', 'Nos', 640.8),
    ('105NNNN015', 'PIPET PASTEUR PLASTIC 3ML NON-STERILE', 'Laboratory', 'Nos', 0.0),
    ('200PIPE017', 'PIPETTE TIPS 1000UL BLUE', 'Laboratory', 'Nos', 0.0),
    ('D08AG0201T', 'POVIDONE-IODINE 10% SOLUTION 200ML', 'Drug', 'Nos', 60.462),
    ('200GLOV021', 'POWDER FREE SURGICAL GLOVES 8.5', 'Consumable', 'Nos', 0.0),
    ('200PREG001', 'PREGNANCY TEST', 'Consumable', 'Nos', 57.6),
    ('R06AD0201E', 'PROMETHAZINE 25MG TABLET', 'Drug', 'Nos', 14.4),
    ('P01BF0601E', 'PYRO/ART 180/60MG FLM-COAT TAB(30X3)BLIS', 'Drug', 'Nos', 0.0),
    ('P01BF0602E', 'PYRO/ART 60/20MG GRAN/SUSPE(30X3)SACHETS', 'Drug', 'Nos', 0.0),
    ('200READ003', 'READING GLASSES ADJUSTABLE', 'Medical Accessories', 'Nos', 0.0),
    ('V06DX0101E', 'READY-TO-USE THERAPEUTIC FOODS (RUTF) 92', 'Nutrition Products', 'Nos', 0.0),
    ('J04AM0601E', 'RIF/ISON/PYRAZ150/75/400MG+ETHA275MG TAB', 'Drug', 'Nos', 0.0),
    ('J04AM0201E', 'RIFAMPICIN/ISONIAZID 150MG/75MG TABLET', 'Drug', 'Nos', 0.0),
    ('J04AM0204E', 'RIFAMPICIN/ISONIAZID 75/50MG DISPERSIBLE', 'Drug', 'Nos', 0.0),
    ('J04AM0502E', 'RIFAMPICIN/ISONIAZID/ PYRAZINAMIDE 75/50/150MG TABLET', 'Drug', 'Nos', 0.0),
    ('200SBOX001', 'SAFETY BOX 5L', 'Consumable', 'Nos', 0.0),
    ('200GOGG001', 'SAFETY GOGGLES', 'Consumable', 'Nos', 0.0),
    ('R03AC0201H', 'SALBUTAMOL 100MCG/DOSE SPRAY', 'Drug', 'Nos', 496.8),
    ('200SHAR002', 'SHARP CONTAINER', 'Medical Accessories', 'Nos', 0.0),
    ('200CATH070', 'SHORT IV CATHETER UU 16G', 'Consumable', 'Nos', 142.44),
    ('200CATH071', 'SHORT IV CATHETER UU 18G', 'Consumable', 'Nos', 226.9848),
    ('200CATH072', 'SHORT IV CATHETER UU 20G', 'Consumable', 'Nos', 175.7376),
    ('200CATH073', 'SHORT IV CATHETER UU 22G', 'Consumable', 'Nos', 172.8),
    ('200CATH074', 'SHORT IV CATHETER UU 24G', 'Consumable', 'Nos', 178.8),
    ('200SLID004', 'Slide 76*26*1MM FROSTED EDGE', 'Laboratory', 'Nos', 81.6),
    ('400SLID001', 'SLIDE BOX', 'Medical Accessories', 'Nos', 0.0),
    ('B05CB0101P0', 'SODIUM CHLORIDE 0.9% ISOTONIC SOLUTION', 'Drug', 'Nos', 662.4),
    ('B05CB0101P', 'SODIUM CHLORIDE 0.9% ISOTONIC SOLUTION 500ML', 'Drug', 'Nos', 662.4),
    ('B05CB0101T', 'SODIUM CHLORIDE 0.9% NASAL DROP 10 ML', 'Drug', 'Nos', 504.03),
    ('Sodium', 'valprote 300mg Sodium valprote 300mg', 'Drug', 'Nos', 5481.6),
    ('135NNNN081', 'SPUTUM CONTAINER 30 ML', 'Laboratory', 'Nos', 0.0),
    ('200GAUZ013', 'STERILE GAUZE 10CMX10CM', 'Consumable', 'Nos', 0.0),
    ('200LANC001', 'STERILE LANCET', 'Consumable', 'Nos', 0.0),
    ('200STOC003', 'STOCK CARDS WITH MOH LOGO', 'Consumable', 'Nos', 132.0),
    ('200STOO002', 'STOOL CONTAINER+CAP AND SPOON 60ML', 'Consumable', 'Nos', 115.2),
    ('200SUCT012', 'SUCTION TUBE CH 5', 'Consumable', 'Nos', 507.6),
    ('200SUCT014', 'SUCTION TUBE CH 8', 'Consumable', 'Nos', 378.72),
    ('J01EE0104E', 'SULFAMETHOX/TRIMETH(COTRIM)800/160MG TAB', 'Drug', 'Nos', 0.0),
    ('J01EE0103E', 'SULFAMETHOX/TRIMETH(COTRIMOX)400/80MGTAB', 'Drug', 'Nos', 26.4),
    ('J01EE0102E', 'SULFAMETHOX/TRIMETH(COTRIMOX200/40MG SYR', 'Drug', 'Nos', 0.0),
    ('200BLAD014', 'SURGICAL BLADE NO 22', 'Consumable', 'Nos', 52.4568),
    ('200SYRI037', 'SYRINGE 10ML + ADAPTER', 'Consumable', 'Nos', 0.0),
    ('200SYRI016', 'SYRINGE UU 10 ML + NEEDLE 21G', 'Consumable', 'Nos', 96.0372),
    ('SYRI00320002300001C', 'SYRINGE UU 2 ML + NEEDLE 23G', 'Consumable', 'Nos', 6152.4),
    ('200SYRI015', 'SYRINGE UU 2 ML + NEEDLE 23G', 'Consumable', 'Nos', 63.6),
    ('200SYRI042', 'SYRINGE UU 5 ML+NEEDLE 21G', 'Consumable', 'Nos', 62.4168),
    ('J05AF0701E', 'TENOFOVIR 300MG TAB B/30', 'Drug', 'Nos', 0.0),
    ('J05AR1203E', 'TENOFOVIR/LAMIVUDINE 300/300 MG TAB B/30', 'Drug', 'Nos', 0.0),
    ('S01AA0901T', 'TETRACYCLINE 1% EYE OINTMENT', 'Drug', 'Nos', 388.8),
    ('A11DA0102E', 'THIAMINE 100MG TABLET', 'Drug', 'Nos', 18.0),
    ('J01XD0201E', 'TINIDAZOLE 500MG TABLET', 'Drug', 'Nos', 50.4),
    ('TONG00050000000100C', 'TONGUE DEPRESSOR WOOD B/100', 'Consumable', 'Nos', 64.8),
    ('B02AA0201P', 'TRANEXAMIC ACID 500MG/5ML INJECTION', 'Drug', 'Nos', 0.0),
    ('200SYRI021', 'TUBERCULIN SYRINGE 1ML+NEEDLE', 'Consumable', 'Nos', 0.0),
    ('200UGEL001', 'ULTRASOUND GEL 250 ML', 'Consumable', 'Nos', 0.0),
    ('200UMBI001', 'UMBILICAL CORD CLAMP', 'Consumable', 'Nos', 64.1148),
    ('200PREG002', 'URINE AND BLOOD RAPID PREGNANCY TEST', 'Consumable', 'Nos', 0.2448),
    ('200URIN004', 'URINE BAG 2L', 'Consumable', 'Nos', 404.4),
    ('200URIN003', 'URINE CONTAINER + LID 60ML', 'Consumable', 'Nos', 114.504),
    ('125NNNN045', 'URINE DIPSTCK 3 PARAMETER TEST', 'Laboratory', 'Nos', 40.8),
    ('200VACU009', 'VACUTAINER TUB13X75MM RED CLOT ACTIV 4ML', 'Laboratory', 'Nos', 93.6),
    ('200VACU003', 'VACUTAINER TUBES K2EDTA 13X75MM 4ML', 'Laboratory', 'Nos', 15.12),
    ('N03AG0102E', 'VALPROIC ACID 200MG TABLET', 'Drug', 'Nos', 42.0),
    ('N03AG0104E', 'VALPROIC ACID 500MG TABLET', 'Drug', 'Nos', 138.0),
    ('A11EA0101E', 'VITAMIN B-COMPLEX TABLET', 'Drug', 'Nos', 13.2),
    ('B02BA0106P', 'vitamin k1 10ml/ml Im inj', 'Drug', 'Nos', 640.8),
    ('200WATE002', 'WATER FOR INJECTION 10ML', 'Drug', 'Nos', 49.5972),
    ('200PIPE019', 'YELLOW TIP FOR PIPETTE 5 - 200 µL', 'Laboratory', 'Nos', 0.0),
    ('J05AF0105E', 'ZIDOVUDINE 10 MG/ML SYRUP 240ML B/1', 'Drug', 'Nos', 0.0),
    ('A12CB0101E', 'ZINC SULFATE 10MG TABLET', 'Drug', 'Nos', 0.0),
    ('A12CB0102E', 'ZINC SULFATE 20MG TABLET', 'Drug', 'Nos', 31.2)
]


def import_catalogue(apply=0):
    apply = int(apply)
    print("== Catalogue import: %s ==" % ("APPLY" if apply else "DRY RUN (nothing is changed)"))
    assert frappe.db.exists("Price List", PRICE_LIST), "missing price list " + PRICE_LIST
    currency = frappe.db.get_value("Price List", PRICE_LIST, "currency")
    made = skipped = priced = 0
    for group in NEW_GROUPS:
        if not frappe.db.exists("Item Group", group):
            print("[create] item group", group)
            if apply:
                frappe.get_doc({"doctype": "Item Group", "item_group_name": group,
                                "parent_item_group": "All Item Groups", "is_group": 0}).insert(ignore_permissions=True)
    for uom in {r[3] for r in CATALOGUE}:
        if not frappe.db.exists("UOM", uom):
            print("[create] UOM", uom)
            if apply:
                frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert(ignore_permissions=True)
    for code, name, group, uom, price in CATALOGUE:
        if frappe.db.exists("Item", code):
            skipped += 1
            continue
        made += 1
        batch = 1 if group in BATCH_GROUPS else 0
        if apply:
            frappe.get_doc({
                "doctype": "Item", "item_code": code, "item_name": name, "description": name,
                "item_group": group, "stock_uom": uom, "is_stock_item": 1,
                "has_batch_no": batch, "has_expiry_date": batch,
            }).insert(ignore_permissions=True)
        if price > 0 and not frappe.db.exists("Item Price", {"item_code": code, "price_list": PRICE_LIST}):
            priced += 1
            if apply:
                frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": PRICE_LIST,
                                "price_list_rate": price, "currency": currency, "selling": 1,
                                "uom": uom}).insert(ignore_permissions=True)
    if apply:
        frappe.db.commit()
    print("items %s: %d, already there: %d, prices %s: %d (of %d in the list)"
          % ("created" if apply else "to create", made, skipped, "set" if apply else "to set", priced, len(CATALOGUE)))
    if not apply:
        print("nothing changed. Add --kwargs \"{'apply': 1}\" to apply.")


def set_pack_sizes_from_names(apply=0):
    """Names such as '... TAB B/30' give the pack size: one Pack = 30 units. Other items need a real delivery note
    (use rwanda_receiving.set_pack_size). Dry run by default."""
    import re

    from healthcare.healthcare.rwanda_receiving import set_pack_size

    apply = int(apply)
    print("== pack sizes from names: %s ==" % ("APPLY" if apply else "DRY RUN"))
    done = 0
    for code, name, group, uom, price in CATALOGUE:
        m = re.search(r"\bB/(\d+)\b", name.upper())
        if group != "Drug" or not m or int(m.group(1)) < 2 or not frappe.db.exists("Item", code):
            continue
        set_pack_size(code, "Pack", int(m.group(1)), apply)
        done += 1
    print("%d item(s) with a pack size in the name" % done)
    if not apply:
        print("nothing changed. Add --kwargs \"{'apply': 1}\" to apply.")
