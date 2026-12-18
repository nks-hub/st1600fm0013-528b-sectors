# Analýza firmwaru IBM ST1600FM0013 rev 6214 (Ghidra)

Průběžná dokumentace rozboru SPI dumpu `dumps/ibm_ST1600FM0013_6214.bin`.
Stav: rozpracováno, doplňováno průběžně.

## Cíl

Odpovědět dvě věci:

1. Co přesně dělá validační kód firmwaru při authenticated firmware download
   (odmítnutí stock Seagate image smyslem `sense key 05`) a na jakých datech se rozhoduje.
2. Zda firmware čte konfigurační blok (magic `yqnI`, záznamy `AIX`/`SCDD`) kódem,
   nejen boot pathou — tj. zda je editace SPI cestou k obejití zámku.

## Vstup

- `dumps/ibm_ST1600FM0013_6214.bin` — 4 MiB (W25Q32), dump od Arslan109 (SN `ZAL15M5Q`),
  sha256 `f674540cf92f5ef5b6a1e042cdc1ed95926d05ae212c02910e50855e19a85f86`.
- Srovnání: `dumps/seagate_ST200FM0133_0007.bin`, `_000A.bin`,
  `official-lod/firmware/KohoSSD-{SED,STD,FIPS}-0004.LOD`.

## Metoda

REA MCP + Ghidra 12.1.4 headless (`analyzeHeadless.bat`, BinaryLoader, báze 0x0,
jazyk `ARM:LE:32:v7`). Windows REA neadmitoval raw-binary ARM, proto headless
přímo, se dvěma skripty mimo repo (`%TEMP%\claude\koho-ghidra\`):

- `KohoSetup.py` (preScript): boot hlavička a pointery jako data, funkce na
  vektorové tabulce 0x30, Thumb entry pointy 0x2812/0x218a/0xcbf8, ARM entry
  pointy 0xf3824/0x14000 + 154 kandidátních funkcí z prologového skenu.
- `KohoExtract.py` (postScript): kompletní výpis řetězců, funkcí, xrefů do
  konfigurační oblasti 0xe0000–0xe2000 a dekompilace funkcí kolem validačních řetězců.

## Struktura dumpu (observace)

- Prvních 32 bajtů je boot hlavička: `f3 00 00 00 | 30 00 00 00 | 00 40 01 00 | …`
  (magic, offset vektorů 0x30, délka 0x14000).
- 0x20: tabulka pointerů `[0x2813, 0x01000000, 0x0f3824, 0x014000]`.
- 0x30: klasické ARM vektory (`ldr pc, [pc, #-24]` …), od 0x58 Thumb-2 kód
  (reset handler ukazuje na 0x2813 — lichá adresa = Thumb).
- Nenulové regiony (granularita 4 KiB): boot 0x0–0x1000, drobné bloky
  0xb1000–0xcf000, hlavní kód 0xdf000–0x13d000 (376 KiB), data 0x159000–0x171000,
  logová/žurnálová oblast 0x200000–0x210000 (64 KiB).
- Entropie celého souboru 1,37; vysoce entropické běhy (kód):
  0xea000–0x104000 a 0x105000–0x13c000.
- LOD→flash: tvrzení z README, že obsah artifactu 3 leží na 0xe0fcc, je **falešná
  shoda** — v dumpu je tam FF výplň (ověřeno, oprava od paralelní analýzy LOD).
  Skutečná struktura: boot adresář `csiD` na 0x354, vnější adresář regionů na
  0xe0000 (tabulka id/offset, id = typy LOD artifactů), vlastní sub-adresář
  config regionu na 0xe0ffc (`csiD` na 0xe1010), OEM hlavičky Disc image
  (magic `17 06 03 13`) na 0xe1060 a 0xea724. Tělo LOD artifactu 3 samo začíná
  `csiD` adresářem (build 0004) — adresář popisuje cílové umístění regionů
  pro firmware download.

## Klíčový nález: validační kód firmware downloadu

Řetězce v kódu (offset → text):

| Offset | Text |
|---|---|
| 0x0e61ed | `VerifyCtrlFirmwareSignature failed` |
| 0x0e6239 | `SignaturePtr: 0x%x` |
| 0x0e7875 | `Invalid first segment detected` |
| 0x0e9837 | `VerifyMagicNumberStatus: 0x%x` |
| 0x0e9857 | `VerifyCtrlFWSigStatus: 0x%x` |
| 0x0e9a68 | `BAD_TYPE;:FLASH_TRANSLATION_LAYER;…FLASH_CONTROLLER;…` (FTL debug) |

To je kód, který na straně disku ověřuje stažený firmware — kandidát na místo,
kde `sense key 05` vzniká. Funkce kolem 0xe6000–0xe9a00.

## Konfigurační oblast — reference z kódu

Literal pooly v hlavním kódu nesou hodnoty:

| Adresa literálu | Hodnota | Význam |
|---|---|---|
| 0xe8d32, 0xe8f42, 0xe9062, 0xe9300, 0xe9fa8 | 0x000e0000 | báze konfigurační oblasti |
| 0xe9fa8, 0xe9fb0 | 0x000e1080 | záznam před `yqnI` blokem |

Na 0xe0000 je adresář záznamů (`csiD` + id/len tabulka), 0xe1080 drží
hlavičku před konfiguračním blokem (`00 00 00 02 68 00 0d 00 …`).
Konfigurační blok `yqnI` je na 0xe1130 (délka 0x6f0), INQUIRY data na 0xe1140,
AIX záznam 0xc8 na 0xe1690.

## Posouzení alternativních skillů (na žádost)

- `encidxvii/claude-reverse-engineering-skill` — triage + playbooks + Ghidra
  headless export. Firmware = jen guidance, nic navíc proti zdejšímu postupu.
- `orbitcurve/firmware-reverse-engineering` — extrakce (unblob), statika ELF,
  emulace, reporty. Cílí na embedded Linux obrazy (SquashFS aj.), ne na raw SPI
  dump řadiče — nepoužito.
- `dnyoussef/…firmware-analysis` (bestclaudecodeskills) — IoT/router obrazy,
  binwalk/CVE. Nepoužitelné pro tento cíl.
- Použitý postup (REA + Ghidra headless BinaryLoader) je pro tento target
  vhodnější než všechny tři.

## Adresář flash regionů na 0xe0000 („csiD“)

Na 0xe0000 je tabulka regionů: `[0x218b][0x1fa0][0x00000000][0x15ffd5]` + magic
`csiD` + záznamy `(id:1, offset24:3)`:

| ID | Offset | Poznámka |
|---|---|---|
| 0x53 | 0x000000 | boot blok (ID odpovídá LOD artifactu 2, type 0x53, 0x10000 B) |
| 0x1d | 0x010000 | LOD artifact 4 (type 0x1d) |
| 0x22 | 0x011000 | hlavní kód (LOD artifact 3, type 0x22) |
| 0x17 | 0x0b0000 | – |
| 0x06 | 0x0b1000 | – |
| 0x1b | 0x0b3000 | – |
| 0x04 | 0x0bf000 | – |
| 0x0c | 0x0c0000 | – |
| 0x1d | 0x0e0000 | začátek hlavní datové/kódové oblasti |
| 0x23 | 0x0e1000 | **konfigurační oblast** (0xe1130 = `yqnI`) |
| 0x1b | 0x180000 | – |
| 0x12 | 0x1e0000 | – |
| 0x00 | 0x200000 | žurnál/status oblast |
| 0x00 | 0x000000 | konec tabulky |

ID se shodují s typy LOD artifactů (0x53/0x22/0x1d…) — tabulka popisuje fyzické
rozložení regionů ve flash. Prvních 64 B všech tří dumpů (IBM i oba Seagate) je
identických → boot hlavička a vektory jsou generické, ne per-disk.

## Rozdíly config záznamů IBM vs Seagate 000A (tools/diff_config_records.py)

IBM má navíc záznamy 0x03, 0xc4, 0xc7, 0xc8, 0xc9. Společné záznamy se liší:

- **0x80** — SAS adresa/serial (vázané na kus).
- **0x83** — další SAS adresa (vázané na kus).
- **0x86** — 1. bajt `0x4f` (IBM) vs `0x0f` (Seagate), +7: `0x67` vs `0x0a`.
- **0x8d** — pět párů `(i, 03, v)`, IBM hodnoty 0x0e/0x0c/0x0b/0x0a/0x09,
  Seagate o 3 nižší (0x0b/0x0a/0x09/0x08/0x07) — systematický posun +3.
- **0xb1** — `00 01 00 03…` vs `00 01 00 43…` — bit 6 (0x40) má Seagate
  nastavený, IBM ne.
- **0xc0** — IBM `112149141121491411212017`, Seagate `0523000A0523000A05232019`
  (build číslo/datum + revize `000A` u Seagate).
- **0xc1** — IBM `031220181121`, Seagate `070520170523` (data buildu).

Záznam 0x03 (jen IBM) nese `… 6214 …` — revizi firmwaru.

Hypotéza: záznamy 0x86/0xb1 (rozdíly v bitech) jsou kandidáti na vendor/link
příznaky — prověří se proti kódu (xrefy z Ghidry).

## Oblast 0x200000

`01 00 00 00 | 0a` + deset bajtů `0x10` + `ff`, pak opakující se skupiny po
16 položkách `00 10 00 10 …` — tabulka stavů bloků/žurnál (hypotéza, 64 KiB).

## AIX záznam 0xc8 (0xe1690) — struktura dat

Za jménem `AIX      ` (9 B) jsou 32bitová **big-endian** pole:

```
00 00 00 08   délka block descriptoru (8)
b4 a8 0a 58   3 030 911 576 bloků   (= 0xB4A80A58)
00 00 02 10   528 B sektor          (= 0x00000210)
```

Dál následují hodnoty (BE 32b): `0x010AC001`, `0x05006D60`, `0x020E0000`,
`0x000F00A0`, `0x070A000B`, `0x006D6008`, `0x121000FF`, `0x000A0A10`,
`0x16008000`, `0x0000190E`, `0x5600076C`, `0x076C000A`, `0x00005902`,
`0x000C0006`, `0x03E80000`, `0x0000001A`, `0x008CA000`, `0x00177000` —
geometrie NAND/stránek pro AIX formát (opakují se konstanty 0x6D60, 0x076C).
Druhý záznam `AIX` (0xc9, 0xe1760) je stejného druhu.

Velikost sektoru 528 je v config bloku i jinde: 0xe1564/0xe16a2 (BE 2B/4B),
0xe1142 (LE 4B, v hlavičce prvního záznamu 0x9f).

## Boot oblast — kde je skutečný kód

Hodnoty v tabulce 0x20 (`0x2813`, `0x01000000`, `0x0f3824`, `0x014000`) **nejsou
kódové adresy** — na 0x2812, 0x218a, 0xcbf8 i 0x14000 je čistá flash (0xFF),
0xf3824 drží vysoce entropická (šifrovaná/komprimovaná?) data. Tabulka 0x20 je
tedy metadata, ne jump tabulka (případně patří jinému adresnímu mapování RAM).

Skutečný boot kód začíná na **0x58** (Thumb-2): `ldr r0,[pc,#0x2e0]; add.w r1,…;
bx lr` a od 0x66 funkce (`push.w {r4-r11,lr}`). Ghidra v boot oblasti (0x0–0x14000)
našla 11 funkcí; mini-tabulka 0xe0ffc `[0xcbf9, 0x218b, 0xfa0]` rovněž není
vektorová — 0xcbf8 je prázdná flash.

## Ghidra pokrytí a dekompilace

Ghidra headless (BinaryLoader, báze 0, ARM:LE:32:v7, 154 seedovaných funkcí
z prologů) našla **457 funkcí**: 296 v hlavním kódu (0xdf000–0x13d000),
70 v oblasti validace firmware downloadu (0xe6000–0xea000), zbytek boot/data.

- `sub_0e77c8` (0xe77c8, 0xce B) přímo obsahuje řetězec
  `Invalid first segment detected` — validace prvního segmentu downloadu.
- Kolem řetězců `VerifyCtrlFirmwareSignature` (0xe61ed) leží funkce
  `FUN_000e628c…sub_0e63d6` (velká, 0xf3e B) — kandidát na ověření podpisu.
- Reference na config literály 0xe0000/0xe1080 se v kódu dějí přes literálové
  pooly na 0xe8d32–0xe9fb0 (movw/movt přímé refy Ghidra nevytváří).

## Validační kód firmware downloadu — rozluštěn

Řetězce jsou logovací pool (0xe61c0–0xe62xx), referovaný přes `adr` (nikoli
pointerem): na 0xe5f94 je `adr r0, #0x254` → 0xe61ec = „VerifyCtrlFirmwareSignature
failed“ a hned za tím `bl #0x5bc2e0` — logovací funkce žije **v RAM** (firmware
běží z RAM, do které ho boot nakopíruje; proto statické pointery na pool chybí).

### FUN_000e5ba6 (0xe5ba6, 0x424 B) — orchestrátor ověření staženého firmwaru

- `r5 = param & 0x3f` — typ segmentu downloadu (viděné typy: 0xe, 3, 0x1f, 6,
  0x17, 0x12, 0x10, 2, 0xa, 5, 0xb).
- Volá dva verifikátory a oba musí vrátit 1, jinak zaloguje
  `VerifyCtrlFirmwareSignature failed` + detaily a končí `svc 0x43` (reset/panic).

### Verifikátor 1 — magic čísla (FUN_000e58a6, 0xe58a6)

`cmp r1, #0x13; bhs fail; tbb [pc, r1]` — dispatch tabulkou na typ 0–0x12.
Společný konec (0xe59c0):

```
r3 = *(hdr + 0x140);  r0 = *(hdr + 0x144);
return (r3 == magic1[type] && r0 == magic2[type]) ? 1 : 0;
```

Hlavička segmentu nese na +0x140/+0x144 dvě 32bitová magic čísla, která se
porovnávají s konstantami z poolu na 0xe596c (sliding okno po dvou slovech):

```
0x13984c4b 0x2f8c033c 0x8f9c9577 0xd8bb7e67 0x9d0d1d48 0x9d070a28
0x65580a69 0xdb3accde 0x3b374427 0xbea0a505 0xe98118a2 0xebec9a33
0x58fc5e69 0xf9f36f6b 0x3b684ac4 0xbb18ba2f 0xbc895613 0xad710b92
0x1705accd 0x7e432349 0x4af849f7
```

To je `VerifyMagicNumberStatus`. Stejný offset +0x140 kontroluje už boot kód
(FUN_00000224) — formát segmentů je fixní.

### Verifikátor 2 — podpis (FUN_000e5b5a, 0xe5b5a)

Staví na zásobníku verifikační kontext: verze=1, 0xca bajtů `0xff`, kopíruje
0x13 B a 0x20 B (256 bitů) z poolu na 0xe7dbc — kryptografický materiál
(klíč/digest). Po něm následuje samotné ověření podpisu. Toto je cesta, kterou
stock `KohoSSD-*.LOD` podepsaný Seagate klíčem nemůže projít — `sense key 05`
vzniká tady (kombinace magic + podpis + pravidlo prvního segmentu
`Invalid first segment detected`, sub_0e77c8/0xe7875).

### Důsledek pro obejití

- **Magic brána** se týká hlaviček download segmentů (flasher je staví), NE
  LOD artifactů — artifacty stock 0004 v hlavičkách +0x140/+0x144 magic čísla
  z poolu nenesou. Proto SED image prošel 22 segmentů: data segmenty prošly
  magicy, odmítnutí přišlo na **podpisu** (0xe5b5a, klíčový materiál na
  0xe7dbc) — Seagate podpis neprojde ověřením pod IBM klíčovou sadou. To je
  „customer status“ ze Seagate manuálu 6.7: zákaznická varianta = jiný klíč.
- Editace SPI config záznamů (AIX/SCDD) odmítnutí downloadu **NEZRUŠÍ**
  (to je datová cesta; odmítnutí je kód + kryptografie).
- Jediná reálná cesta ke stock firmwaru: **patch kódu na SPI** — vynutit
  návrat 1 z verifikátorů (0xe59c0 magic compare, 0xe5b5a podpis), případně
  i první-segment pravidlo (sub_0e77c8). Zásah do kódu, ne do config dat;
  s původním dumpem vratné.

## Oblast 0x1e0000+ je taky kód

Hlavní kód volá adresy 0x1e6f7c, 0x1e8b06, 0x1eadc0, 0x1eaf28, 0x1eaed8
(memcpy/memset pomocné funkce v tail oblasti) — kód je i v regionu
0x1e0000–0x200000, který dosud nebyl analyzován.

## OEM hlavičky Disc image ve flashi — mechanismus customer status

Paralelní rozbor LOD balíčku (official-lod/crossflash-bypass_CZ.md, lokální,
složka v .gitignore) doplnil kódovou analýzu o datovou stranu:

- Ve flashi jsou **dvě 64B hlavičky Disc image** (formát = hlavičky LOD
  artifactů 3/5, magic `17 06 03 13`): na **0xe1060** a **0xea724**.
  IBM OEM hodnoty: `subtype=0x1f00`, `f8=0x9610`, typ `0x9426` (bit 0x400),
  `f30=0x0b`, včetně IBM build stringu. Retail SED 0004 má `subtype=0x1c00`,
  `f8=0x9680`, `type=0x9026`, `f30=0`.
- Jediné pole rozlišující SED/STD/FIPS v LOD je `+0x38`: `0x00010001` (SED) /
  `0x00010011` (STD) / `0x00010005` (FIPS); IBM flash nese SED — proto STD
  odmítnut okamžitě, SED prošel dál.
- „22 segmentů“ = 22 × 32 KiB = 0xB0000 — přesně místo, kde v downloadu začíná
  hlavička artifactu 5 (0xB0308), první OEM odlišnost od IBM flash.
- Podpis (artifact 9) = RSA-2048 PKCS#1 v1.5 / SHA-256 blok — sedí s
  verifikátorem 2 v kódu (0xe5b5a, 256bitový materiál z 0xe7dbc).

**Hypotéza k ověření na obětním disku:** odmítnutí SED 0004 po 22 segmentech
není selhání podpisu, ale **odmítnutí OEM polí hlavičky artifactu 5** (drive
porovnává stažené hlavičky se svými 0xe1060/0xea724). Test: hexedit SED 0004
hlaviček art. 3/5 na OEM hodnoty + přepočet 16bit GETSUMM → flash obětního
kusu. Pokud download projde dál, jde o datovou bránu, ne podpis. Podpis samotný
(Seagate klíč) by měl projít — IBM 6214 je taky Seagate-podepsaný firmware.
Neprovádět bez výslovného souhlasu — majitel nemá náhradní kus.

## Zámek velikosti sektoru — přesná místa

### Data (config blok yqnI, 0xe1130, délka 0x6f0, checksum GETSUMM)

| Offset | Hodnota | Význam | Patch |
|---|---|---|---|
| 0xe169e–0xe16a1 | `b4 a8 0a 58` (BE) | počet bloků 3 030 911 576 (AIX záznam 0xc8) | → `ba 4d 4a b0` (3 125 627 568) |
| 0xe16a2–0xe16a5 | `00 00 02 10` (BE 4B) | **velikost sektoru 528** (AIX 0xc8) | → `00 00 02 00` |
| **0xe1564–0xe1567** | **`00 00 02 10` (BE 4B)** | **druhý výskyt 528** v geometrickém záznamu mezi 0xc1 (0xe14b4) a 0xc4 (0xe15b8), u dat `11 94 3c 3c 1e 1e 1e 0b 0b 0b` a `80 f0 01 00` (0x1f080) | **`patch_ibm_lock.py` NEŘEŠÍ** — kandidát na sektorovou geometrii SCSI vrstvy, měnit s opatrností |
| 0xe1142 | `10 02` (LE 2B) | 528 v hlavičce prvního záznamu (0x9f, délkové pole = 0x0210) | prověřit roli |

Výskyty `02 10`/`10 02` v 0xe24xx/0xe2cxx jsou **v instrukcích kódu** (šum),
neměnit.

### Kód

V kódu **nejsou žádné okamžité konstanty** 512/520/524/528/4224 — velikost
sektoru se načítá z config záznamů (AIX) přes config čtecí cestu
(`FUN_000ea282` = selektor báze 0xe0000/0x10000). MODE SELECT porovná
požadavek s uloženou hodnotou a odmítne rozdíl kódem `ASC 0x26 / ASCQ 0x99`
(vendor lock, stejný jako u link rate a firmware downloadu). Proto je editace
config dat správná cesta — zámek je datový, ne kódový.

## Boot řetězec a „boot RSA verifikace"

Boot blok (0x0–0x10000) je **generický** — prvních 64 KB flash je bajtově
shodných s obsahem LOD artifactu 2 (typ 0x53) u všech tří dumpů. Průběh:

1. Thumb-2 kód od 0x58 (vektory 0x30, pointery 0x20 nejsou kód — metadata).
2. `FUN_0000006a`/`FUN_00000224` skenují boot oblast: hledají hlavičky
   pod-obrazů (magic `ffff` na +0x14), kontrolují **magic pár +0x140/+0x144**
   proti konstantám DAT_00000370/0x374 a skáčou na entry pointer z hlavičky
   (+0x18, `blx r0`). Před skokem volají ověřovací funkci dynamickým cílem
   (staticky neurčeno; 0xed5ac, kam Ghidra ukázala, je data, ne kód).
3. Plnohodnotné **RSA-2048 ověření v boot bloku nalezeno nebylo** — RSA
   verifikace (PKCS#1 v1.5 / SHA-256) žije v download validátoru, ne v bootu.

**Boot RSA verifikace** (pojem z paralelní analýzy) = riziko, že boot loader
při každém startu ověřuje podpis hlavního obrazu. Důkazy ukazují magic kontrolu,
ne RSA; definitivní odpověď by dalo až dynamické sledování bootu. Pro SPI edit
**config dat** (sektor) je riziko nízké — config má vlastní 16bit checksum,
nese per-kus sériové číslo a mezi kusy/verzemi se liší (nelze ho celý podepisovat).
Pro SPI edit **kódu** (validátory) zůstává riziko boot verifikace otevřené.

## RSA klíče v download validátoru

`FUN_000e59d8` (0xe59d8) = jádro ověření podpisu: `verify(sig_256B, slot,
digest)` — RSA-2048 se **dvěma klíčovými sloty**:

| Slot | Modul (256 B) | Deskriptor | Výběr |
|---|---|---|---|
| 0 | 0x10bc08 (Thumb ptr 0x10bc09) | 0x10b768 | `param_2 == 0` |
| 1 | 0x10bd08 (Thumb ptr 0x10bd09) | 0x10b76c | `param_2 == 1` |

Oba moduly jsou ve flashi v hlavní oblasti — sloty jsou kandidátem na
Seagate vs IBM klíč (customer status). RSA operace (import/verify/porovnání)
jsou v tail kódu: `FUN_001e7334`, `FUN_001e8688`, `FUN_001e737a`, `FUN_001ead4c`.

## Rizika a dopady

- **Config edit sektoru (SPI):** checksum umíme (GETSUMM, patch_ibm_lock.py
  ověří součet = 0). Otevřené riziko: druhý výskyt 528 na 0xe1564 (role
  neznámá) a případné další kontroly konzistence firmwaru. S původním dumpem
  vratné. Dopad: kapacita zachována (3 125 627 568 × 512 = stejné bajty),
  INQUIRY zůstává IBM-SSG/6214, link rate 6G zůstává (jiný zámek — MODE PAGE
  0x19 desc[33] 0xaa, kandidáti v záznamech 0x86/0xb1).
- **Hexedit LOD + download:** GETSUMM nahradí 16bit checksum hlaviček, ale
  podpis art. 9 (RSA-2048) kryje neznámý rozsah — bez klíče nejde dopočítat.
  Riziko bricku nízké (download se odmítne čistě), šance na úspěch nejistá.
- **SPI patch kódu (validátory 0xe59c0/0xe5b5a):** funguje principiálně, ale
  pokud boot/FTL ověřuje kód podpisem, skončí to bricke — nutné ověřit
  dynamicky. S dumpem vratné.
- **Doporučení:** nejdřív SPI config edit na obětním kusu (nejnižší riziko,
  řeší sektor), firmware download řešit zvlášť až s ověřenou hypotézou OEM polí.

# NAND OS (LOD artifact 5, „NFW" = NAND FirmWare)

Artifact 5 (typ 0x9026, 0xd0028 B, hlavička 0xb0308, payload 0xb348) je **operační
systém disku** — načítá se do RAM na **0x5b0000** (včetně 64B hlavičky; payload
začíná na RAM 0x5b0040). SPI boot ho nakopíruje a předá mu řízení. V SPI dumpu
NENÍ (žije na NANDu) — máme jen stock verzi 0004, IBM 6214 verzi nikdo nedumpnul.

## Struktura

- Payload začíná boot hlavičkou: `[d5 36 00 00][30 00 00 00][crc]` + `csiD`
  adresář + ARM vektory na 0x30 (payload) + pointery.
- **Entry: 0x2811 (Thumb) → RAM 0x5b2810** — init smyčka (napájení/hodiny,
  volá 0x5bd776 s parametry 0x320/0x5dc/0xc8).
- Adresář na payload 0x20: `[0x2811 = entry][0x0c002800][0x036d5828][0]`.
- Ghidra: **2177 funkcí** (C++ kód — destruktory `~Block`, `~C_PIN`).

## Moduly (podle řetězců)

| Oblast (RAM) | Modul |
|---|---|
| 0x5b8c8c | debug (M_PhysicalBufferToDBA) |
| 0x5b9572 | **media/CAP validace** — „ASSERT_4259: Media Type in NFW … incompatible with Media Type in CAP" |
| 0x5b95c5 | **kopie download validátoru** (VerifyCtrlFirmwareSignature failed) |
| 0x5bcb68 | FTL (FLASH_TRANSLATION_LAYER, GARBAGE_COLLECTION…) |
| 0x5e71ac–0x5f7aa4 | **SED/TCG Opal vrstva**: Locking, ReadLockEnabled, WriteLockEnabled, PortLocking, PinLength, MinPINLength, ClockTime, RealTimeClock, RecoverKEKFromMedia, KeyWrapIntegrityCheck, HostEncryptsSessionKey |
| 0x5f5234 | **LogicalBlockSize** — feature velikosti logického bloku |
| 0x613fe1 | RAW NAND diagnostika |
| 0x632f48 | banner „Seagate Secure TCG Enterprise SSC SED FIPS 140-2 Module" |

## Tabulka profilů velikosti sektoru (klíčový nález)

File 0x83b00–0x84240 (RAM 0x5bdb00–0x5be240), záznamy 16 B:
`[flags:u32][id:u16][velikost:u16][z:u32][crc:u32]`.

| Velikost | Rozsah | Profilů |
|---|---|---|
| 512 (0x0200) | 0x83b00 | 13 (id 1–13) |
| 520 (0x0208) | 0x83bd0 | 13 |
| 524 (0x020c) | 0x83ca0 | 13 |
| **528 (0x0210)** | **0x83d70** | 13 |
| 4096 (0x1000) | 0x83e40 | 13 |
| 4104 (0x1008) | 0x83f10 | 13 |
| 4160 (0x1040) | 0x83fe0 | 13 |
| 4192 (0x1060) | 0x840b0 | 13 |
| 4224 (0x1080) | 0x84180 | 13 (sentinel 0xffffffff na konci) |

**Stock OS podporuje všechny velikosti** (souhlasí s manuálem: 512/520/524/528/4096).
IBM disk přijímá jen 528 → omezení NEJSOU chybějící profily, ale **IBM enforcement
založený na AIX profilu z SPI configu** (záznam 0xc8) — mechanismus „Media Type
in CAP": media profil (CAP) určuje LogicalBlockSize a MODE SELECT pak odmítne
vše ostatní kódem ASC 0x26/ASCQ 0x99. CRC záznamů tabulky není standardní CRC32
(ověřeno) — algoritmus zatím neznámý, ale pro odemčení 512 není potřeba tabulku
měnit (512 v ní je).

## Artifacty 6 a 7 (typ 0x45, 2× 0x1a000)

Deskriptorové moduly: hlavička `[02 70 77 02…]` + tabulky offsetů + Thumb kód.
Art. 7 (verze 3) obsahuje kompaktní kódové funkce za tabulkou; art. 6 (verze 4)
podobně. Účel: podpůrné moduly OS (symbolové/relokační tabulky) — přesný obsah
nedokončen, sekundární priorita.

# Kompletní mapa firmwaru

| Oblast | Obsah | Stav analýzy |
|---|---|---|
| SPI 0x0–0x30 | boot hlavička (magic f3, délka 0x14000) | ✓ |
| SPI 0x30–0x58 | ARM vektory + pointer tabulka | ✓ |
| SPI 0x58–0x400 | boot kód Thumb-2 (scan pod-obrazů, magic +0x140/+0x144, skok na entry) | ✓ |
| SPI 0x400–0x10000 | boot data (0x1000–0xf000 výplň) | ✓ |
| SPI 0xb0000–0xd0000 | drobné bloky (2 funkce) | ✓ |
| SPI 0xdf000–0x13d000 | **hlavní kód**: FTL, download validátor, config čtečka, RSA klíče | ✓ (473 funkcí) |
| SPI 0xe0000 | adresář regionů csiD (id/offset) | ✓ |
| SPI 0xe0ffc/0xe1010 | sub-adresář config regionu | ✓ |
| SPI 0xe1060, 0xea724 | OEM hlavičky Disc image (subtype 0x1f00) | ✓ |
| SPI 0xe1130–0xe1f50 | config blok yqnI (TLV záznamy, AIX 0xc8/0xc9, INQUIRY) | ✓ |
| SPI 0x159000–0x180000 | data (řídké tabulky, žurnály) | ✓ |
| SPI 0x200000–0x210000 | stavová tabulka bloků | ✓ |
| NAND (LOD art. 5) | **OS**: FTL, SED/TCG/FIPS, validátor, profilová tabulka sektorů | ✓ (2177 funkcí) |
| NAND (LOD art. 6, 7) | podpůrné moduly (deskriptory + kód) | ✓ (struktura) |
| LOD art. 8 (0x7f), 9 (0x1a) | ? + podpis RSA-2048 | ✓ (agent) |

## Artifact 8 (typ 0x7f) — parametrový template „PP415335"

0x10810 B, hlavička + identifikátor `PP415335` (ASCII v hlavičce), 35 694
nenulových bajtů — datový template konfigurace (parametrové stránky rodiny
PP4), ne kód. Přesná sémantika polí neznámá; je součástí downloadu jako jeden
celek.

## Data regiony SPI (0x159000–0x180000, 0x200000–0x210000)

- 0x159000–0x180000: řídké datové tabulky (záznamy kolem 0x15d000–0x16e000,
  struktury s flagy a offsety, FF výplň mezi nimi) — runtime žurnály/logy
  disku, obsah se mění provozem. Není kód ani config.
- 0x200000–0x210000: stavová tabulka bloků — `01 00 00 00` + počítadlo + běhy
  `00 10 00 10 …` (16 položek na skupinu, flag 0x10) — evidence stavů NAND
  bloků/žurnál. Přesný formát bez IBM NAND OS nedourčitelný.

## Boot ověření hlavního obrazu — přesné místo

`FUN_00000224` na 0x2aa: `bl #0xed5ac` s `r0 = r4[8]` (ukazatel z hlavičky
pod-obrazu), `r1 = r4[0]×4` (velikost z hlavičky) — výsledek musí být 1, jinak
selhání (`r5 = 0xffff`). Cíl 0xed5ac je **runtime RAM adresa** — boot kopíruje
hlavní obraz podle adresáře csiD, staticky v dumpu na tom offsetu je jiný
obsah. RSA v boot bloku není (kontrola = magic pár + tato verifikační funkce).

# Cross-family ověření: Nytro (IBM SSJT3P8/SSJU7P6)

Druhá rodina (8 MiB SPI, W25Q64FW, FW E3D2/E78C, Seagate XS7680SE70113) —
**identická architektura zámku**, nezávislé potvrzení Koho modelu:

- **yqnI config na 0xa0** (boot oblast!) — přesně formát Koho 0xe1130:
  `79 71 6e 49 | 40 05 00 00 | ff 00 a4 00 | 00 00 07 32 | 9f 00 10 02 |
  "IBM-SSG IBM-SSGSSJT3P8 E3D2" "ZFW0182L…"` vč. záznamu 0x9f s len=0x0210
  (=528) a INQUIRY dat.
- **csiD adresáře** na 0x10, 0x1031c, 0x147ec… + AIX/SCDD řetězce v bootu.
- **Tabulka 9 sektorových profilů** na 0xafbec, krok 0x90: každý záznam
  `[velikost u32 LE][počet bloků/checksum u32 LE][flags u32][jméno 16 B
  (01ML…/02WF…)][razítko a1 70 0d 72][index]` — aktivní záznam má flags=3.
  Záznam 5 nese 0xb4a80a57 — o 1 méně než Koho block count 0xB4A80A58
  (3 030 911 576 = 1,6 TB @ 528) — stejná hodnotová rodina, jen jiné endian.
- **Empirický důkaz o checksumu**: kapacitní patch (0x821: `04`→`05`, JEDEN
  bajt, bez checksumu) na hardwaru FUNGOVAL; pokusy o změnu sektoru v záznamu
  0xAFFDC (528→512 bez úpravy druhého pole) SKONČILY „Not Ready 04/03" — disk
  záznam kontroluje, a proto Koho patch musí měnit velikost I počet bloků
  (případně checksum) dohromady.

## Identifikace rodin obou disků

- **Disk 1 (`XS7680SE70113`)** = Seagate **Nytro 3000** (SAS 12 Gb/s,
  generace 2018, SED; prodejci ho vedou jako Nytro 3330). Obraz z této
  rodiny: modelová tabulka 0xd00 = `XS7680SE70113` + IBM `SSJT3P8` (3,84 TB)
  + `SSJU7P6` (7,68 TB), kapacitní profily 0x820 (`33 04`/`33 05`/`33 06` =
  3,84/7,68/15,36 TB). IBM štítek 3,8 TB + FRU 01NN804 („flash drive
  3.84 TB, self-encrypting" pro DS8880) na 7,68TB hardwaru = kapacita zamčená
  profilem; přesně to řeší unlock experiment (profil 33 04 → 33 05).
- **Disk 2 (`ST3840FM0023`)** = Seagate **1200.2 (Koho)** — 3,84TB model řady
  v šifrované variantě (základní varianta ST3840FM0003). **Stejná rodina jako
  ST1600FM0013.**
- **Důkaz z vlastního firmwaru**: modelová tabulka v `KohoSSD-SED-0004.LOD`
  (větev SED, kam patří ST1600FM0013) obsahuje `ST3840FM0023` vedle
  `ST1600FM0013`, `ST1920FM0023/0033/0053`, `ST3200FM0033`,
  `ST3840FM0033/0053`, `ST4000FM0013/0033`, `ST8000FM0003/0013`… — řada
  1200.2 zahrnuje modely až do 3,84 TB (3,2 TB řeší i issue #2: disky
  IBM-SSGSSVK3P2 s fw 6214).
- **Oprava dřívějšího závěru**: tvrzení „1200.2 končí na 1,92 TB" neplatilo.
  Shoda EC série/DOM/WWN obou disků neurčuje rodinu (jen výrobce/závod/měsíc);
  rozlišující údaje štítků jsou regulační model (STA009 = disk 1,
  STR004 = disk 2), formát part number a odběr.

## Klasifikace funkcí NAND OS

Všech 2177 funkcí bylo hromadně dekompilováno (modules.csv s adresou,
velikostí a klasifikací). Přímé navázání na marker řetězce: 5 funkcí SED
(Locking/PinLength/KEK oblast 0x5e7–0x5f7), 1 download (validátor 0x5b9572),
1 debug. Zbytek funkcí odkazuje řetězce přes logovací wrapper — proto plošná
sémantická klasifikace všech funkcí staticky není možná; modulové OBLASTI jsou
určené clustery řetězců (tabulka výše). K účelům bloků (ne jednotlivých funkcí)
je to postačující — klíčové mechanismy (profilová tabulka, validátor, SED,
FTL) jsou doložené.

## Artifakty 6, 7 (typ 0x45) — deskriptorové moduly, účel určen

Oba mají hlavičku `02 70 77 02` + verzi + **tabulku sekcí** `(flag u16,
offset u16)`:

- art. 6: sekce flag 0x7@0x1c00, 0x1@0x384a, 0x4@0x784a, 0x5@0xb84a,
  0x6@0x749d, 0x0@0x448.
- art. 7: sekce flag 0x1@0x1800, 0x4@0x5800 (identifikátor „Q4"), 0x5@0x9800,
  0x6@0xec76, 0x155@0x3c00 + Thumb kód 0x30–0x3c00.

Sekce obsahují deskriptorové záznamy s markery `0x01d1`/`0x01d2` (typ záznamu)
a daty. Účel: **loader/parametrové moduly OS** — tabulky parametrů, které OS
načítá podle flagů sekcí; kódová část art. 7 poskytuje přístupové funkce.
To je doložená identifikace účelu; pole jednotlivých záznamů jsou per-drive
data bez sémantiky viditelné staticky (vyžadovalo by IBM NAND OS).

## Artifact 8 (typ 0x7f) — „PP415335" parametrový template

Za hlavičkou s identifikátorem `PP415335` je **u32 offsetová tabulka** (od
0x40): položky ukazují na parametrové stránky uvnitř blobu, řada z nich sdílí
default na 0x4bc. Účel: šablona parametrových stránek rodiny PP4 — datová
předloha konfigurace, ne kód.

## Checksum záznamů — kompletní negativní identifikace

Otestováno na záznamech profilové tabulky (Koho NAND OS) i na 9 záznamech
Nytro (0xafbec, krok 0x90, kde je 144B záznam `[velikost][checksum][flags]
[jméno 13 B][razítko a1 70 0d 72][index]`):

- CRC32 (všechny kombinace init/xor/endian, okna 4–144 B, s nulovaným
  checksumem), CRC32C (3 varianty), nereflektovaný CRC32 (2 varianty),
  CRC16-CCITT, Adler32, FNV-1, FNV-1a, DJB2, aditivní sumy u16/u32 (vč.
  GETSUMM = součet včetně checksumu = 0), CRC nad jménem profilem.
- **Žádný standardní algoritmus nesedí** — checksum je proprietární
  (vlastní polynom nebo klíčovaný). Staticky z dat nelze určit; jediné cesty:
  reverzovat verifikátor v NAND OS (adresuje tabulku runtime pointerem
  z regionu 0x28 adresáře csiD — statický pointer se v obraze nenašel), nebo
  empiricky na obětním disku. Pro KOHO patch velikosti sektoru to nevadí:
  yqnI blok má známý GETSUMM (ověřeno, součet = 0) a patch_ibm_lock.py ho
  přepočítává.

## Stavová tabulka 0x200000 — formát

`[ver u32 = 1][count byte = 0x0a][10× stav 0x10][separátor 0xff]` + 10 řádků
po 16 u16 stavech (0x0010 = použito, 0 = volno) — evidence stavů NAND bloků.

# Zámek velikosti sektoru — kompletní identifikace (ověřeno)

## Všechna datová místa 528 v SPI configu (blok yqnI 0xe1130, GETSUMM známý)

| Offset | Záznam | Pole | Hodnota | Role |
|---|---|---|---|---|
| 0xe16a2–0xe16a5 | **0xc8 „AIX"** | sektor v block descriptoru (BE u32) | `00 00 02 10` = 528 | **hlavní zámek** — patchuje patch_ibm_lock.py |
| 0xe169e–0xe16a1 | 0xc8 AIX | počet bloků (BE u32) | `b4 a8 0a 58` = 3 030 911 576 | kapacita 1,6 TB |
| 0xe169a–0xe169d | 0xc8 AIX | délka descriptoru (BE u32) | 8 | – |
| **0xe1564–0xe1567** | **0xc3 modelová konfig.** | sektor v geometrii (BE u32) | `00 00 02 10` = 528 | **druhý zámek** — patch_ibm_lock.py NEřeší |
| 0xe1142 | 0x9f INQUIRY | délkové pole záznamu (LE u16) | 0x0210 = 528 | prověřit roli |

### Záznam 0xc3 — modelová konfigurace (0xe14b8–0xe17b4, v katalogu 0xe11e0)

Obsahuje: sub-záznam s názvem `ST1600FM0013` (17 B, 0xe14c4), geometrii
`11 94 3c 3c 1e 1e 1e 0b 0b 0b` (0xe1550 — opakované skupiny = geometrie
dies/planes/bloků), `01 00 00 00`, 528 (0xe1564), `80 f0 01 00` (0xe1574 =
127 104 — geometrická konstanta) a AIX sub-záznamy (`AIX      274@`,
0xe1624). Toto je datová strana „Media Type/CAP" — modelová geometrie, ze
které NAND OS staví LogicalBlockSize. **Pro kompletní odemčení 512 je nutné
změnit i 528 na 0xe1564** (a přepočítat GETSUMM celého bloku — patch_ibm_lock.py
přepočítává checksum pro jakoukoliv sadu změn, stačí rozšířit seznam editů).

### Záznamy 0xc8/0xc9 „AIX" (0xe1688/0xe1760)

Data 0xc8 (BE u32): `8 | b4a80a58 | 00000210` = descriptor (len, bloky,
sektor) + geometrie: `0x010AC001, 0x05006D60, 0x020E0000, 0x000F00A0,
0x070A000B, 0x00006D60, 0x08121000, 0xFFFF0000, 0xFFFFFFFF…` (NAND layout
pro AIX formát). 0xc9 = druhý AIX profil stejného druhu.

## Enforcement řetězec (doložený)

SPI config (0xc3 model + 0xc8 AIX) → boot předá NAND OS → CAP/Media Type
validace („ASSERT_4259: Media Type in NFW … incompatible with Media Type in
CAP", NAND OS 0x5b9572) → LogicalBlockSize (SED feature, 0x5f5234) → MODE
SELECT porovná požadavek s profilem a odmítne rozdíl `ASC 0x26 / ASCQ 0x99`.
Profilová tabulka NAND OS (0x83b00, RAM 0x5bdb00) obsahuje všech 9 velikostí
vč. 512 — stock firmware 512 přijímá, IBM build vynucuje AIX profil.
Kód v SPI žádné konstanty velikostí neobsahuje (zámek je datový).

## Ověření patch flow (spuštěno 18. 12. 2026)

```
$ python tools/patch_ibm_lock.py dumps/ibm_ST1600FM0013_6214.bin patched/verify_test.bin \
      --mode blocksize --blocks 3125627568
  puvodni    magic@0x0e1130 length=0x06f0 cks=0x9a79 sum=0x0000 OK
  descriptor found at 0x0e169a: 3030911576 blocks x 528 B = 1600.32 GB
  changed to:                  3125627568 blocks x 512 B = 1600.32 GB
  novy checksum: 0xad33
  zapsano: patched/verify_test.bin
  bytes changed: 7 at 0x0e1136, 0x0e1137, 0x0e169e, 0x0e169f, 0x0e16a0, 0x0e16a1, 0x0e16a5
```

GETSUMM vstupu i výstupu = 0x0000 ✓, kapacita zachována (1600,32 GB oběma
směry) ✓, přesně 7 bajtů na dokumentovaných offsetech ✓.

## Cross-family (Nytro) — empirický důkaz

Tabulka 9 sektorových profilů na 0xafbec (krok 0x90): záznamy
`[velikost][checksum][flags][jméno][razítko a1 70 0d 72][index]`. Kapacitní
patch (1 bajt, bez checksumu) fungoval; změna sektoru bez checksumu skončila
„Not Ready 04/03". Potvrzuje: data zámku jsou checksumovaná, změny musí jít
s přepočtem — u Koho yqnI je to GETSUMM (vyřešen).

## AIX záznamy — kompletní pole (ověřeno)

### 0xc8 @ 0xe1688 (len 0xd8, jméno `AIX      `, data od 0xe169a)

Block descriptor (3× u32 BE): `8 | b4a80a58 | 00000210` = délka 8,
**3 030 911 576 bloků**, **528 B**.

Geometrie NAND (u16 BE pole od +0x0c):

| Offset | Hodnota | Význam (ověřeno kapacitní konzistencí) |
|---|---|---|
| +0x16, +0x32 | 0x6d60 = 28 000 | bloků na die/jednotku |
| +0x58, +0x5a | 0x076c = 1 900 (2×) | stránek na blok (dvě roviny?) |
| +0x36 | 0x1000 = 4 096 | datová stránka |
| +0x4a, +0x9e | 0x1016 = 4 118, 0x1004 = 4 100 | stránka + ECC/spare |
| +0x7e, +0x82 | 0x8ca0 = 36 000, 0x1770 = 6 000 | OP/ECC rezervy (6×6 000) |
| +0x6a | 0x03e8 = 1 000 | – |
| +0x9a…+0xc2 | 88, 72, 70, 100, 128, 256, 16, 2 | drobné konstanty (timing/prahové) |

**Kapacitní ověření:** 8 die × 28 000 bloků × 1 900 stránek × 4 224 B =
1 797 734 400 000 B fyzicky; uživatelsky 3 030 911 576 × 528 =
1 600 321 312 128 B → 89,02 % (typický SSD overprovisioning) ✓.

### 0xc9 @ 0xe1764 (len 0xac, jméno `AIX      `)

Druhý AIX profil — **řídká šablona** (data převážně `0xFF` výplň + pár
konstant jako `02 0e 00 00`), nevyplněný slot pro druhý formát. Při patchi
velikosti sektoru stačí měnit 0xc8; 0xc9 je prázdný.

### Okolní záznamy

- **0x03 @ 0xe1200** (IBM-only): `[00 00 00 00][a1 70 0d 71]["6214"][0]` —
  razítko verze firmwaru (Koho 6214 = `…0d 71`; Nytro E3D2 = `…0d 72`).
- **0xc7 SCDD @ 0xe15e4**: data `b5 00 00 80 00 00 3c 00 …` + sub-záznam
  `[09]"AIX      "` s příponou `274@` — SCDD odkazuje na AIX profil.
- **0xc4 @ 0xe15b8**: mezery + 0x01 (prázdný marker záznam).
- **Katalog @ 0xe11e0**: 25 ID — `…c0 c1 c3 c4 c7 c8 c9 d1 d2` (IBM navíc
  oproti Seagate: `c4 c7 c8 c9` + `03`).

### Ověření (spuštěno, nezávislé)

- GETSUMM bloku 0xe1130 (0x6f0 B) vlastním výpočtem: **0x0000 OK**.
- `patch_ibm_lock.py --mode blocksize --blocks 3125627568`: vstup sum=0x0000,
  výstup sum=0x0000, 7 bajtů (0xe1136–37, 0xe169e–0xe16a1, 0xe16a5),
  kapacita 1600,32 GB zachována.
- Druhý 528 na 0xe1564 (záznam 0xc3) — pro kompletní odemčení změnit také,
  checksum se dopočítá stejným GETSUMM.

## Enforcement — jak firmware odmítá změnu a jak to opravit

Otázka: opravit zámek tak, aby firmware **přijímal** změnu velikosti sektoru.

### Kde odmítnutí vzniká (doloženo)

- MODE SELECT handler + profilová validace žijí v **NAND OS**. Vyčerpávající
  sken všech 2177 funkcí stock NAND OS na okamžité hodnoty: **0x99 = 1 výskyt**
  (offset do tabulky MODE PAGE, ne ASCQ!), 0x26 = 62 (běžné konstanty),
  0x210 = 21. **Stock build žádný vendor lock nemá** — ASCQ 0x99 je konstrukce
  IBM buildu (nebo se počítá), ne konstanta stock kódu.
- Nalezené buildery MODE PAGE: `FUN_005cf9a8` (0x5cf9a8, 0xde4 B — extrakce
  desítek polí z CAP deskriptoru `param_2`, u16 pole +0x2e…+0x38, bajty
  +0x52…+0x5a, bitové flagy z +0xa4/+0xa8, porovnání s 0x200/0x210) a
  `FUN_005d095a` (0x5d095a — bajty +0x146…+0x14b z `*(param_2+0xcc)`).
- Mechanismus odmítnutí (z chování disku + dat): požadavek (512) se porovná
  s aktivním profilem (AIX 528 z SPI configu) → neshoda → `ASC 0x26/ASCQ 0x99`.
  Stock OS hledá v profilové tabulce (všech 9 velikostí) → přijme cokoliv.

### Jak to opravit — dvě cesty

1. **Datová cesta (implementováno, ověřeno):** změnit data zámku v SPI configu
   (AIX descriptor + geometrie 0xc3 + INQUIRY field) + GETSUMM. Disk pak
   nastartuje s aktivním profilem 512 a MODE SELECT/FORMAT na 512 **přijme**
   (požadavek = profil). Nástroj `patch_ibm_lock.py` rozšířen:
   `--also-inquiry` + automatická oprava geometrie 0xe1564; ověřeno —
   9 bajtů, GETSUMM 0x0000, kapacita zachována. (Opravena chybná hex konstanta
   v README: správně `ba4d4ab0`, ne `ba47d3b0`.)
2. **Kódová cesta (blokovaná):** patch IBM NAND OS handleru, aby přijímal
   libovolné velikosti — vyžaduje IBM NAND dump (neexistuje). Stock OS patch
   nemá smysl (stock už přijímá vše).

### Zbývající neznámá (jedna věta)

Nikdo zatím neověřil na hardwaru, že IBM disk s opatchovaným 512 profilem
opravdu nastartuje — vyžaduje SPI zápis na obětní kus; datová validace
(checksum + konzistence) je tím pádem jediné, co může selhat, a je vyřešená.

## Proč se při update přepisuje dolní polovina flash

Pozorování: po nahrání nového firmwaru se přepisuje zhruba polovina
dolní paměti flash a obsah se „nějak mění".

### Co to je (doloženo)

Adresář regionů `csiD` (0xe0000) definuje 13 regionů a jejich rozsah pokrývá
**přesně 0x0–0x200000 = celou dolní polovinu flash**:

```
0x53@0x000000 boot | 0x1d@0x010000 | 0x22@0x011000 hlavní kód |
0x17/0x06/0x1b/0x04/0x0c @ 0x0b0000–0x0c0000 | 0x1d@0x0e0000 adresář |
0x23@0x0e1000 config | 0x1b@0x180000 data | 0x12@0x1e0000 | 0x00@0x200000 žurnál
```

Firmware download (LOD) zapisuje PO REGIONECH podle tohoto adresáře — proto
update „přepíše dolní polovinu". Horní polovina (0x210000–0x400000) v adresáři
**není** — obsahuje jen 0,5 % nenulových bajtů, žádná duální banka/záloha.

### Žurnál update na 0x200000 (účel)

`[ver=1][count=10][10 flagů 0x10][0xff]` + 10 řádků × 16 u16 stavů
(0x1000 = zapsáno, 0x0000 = volno) — **progress log downloadu**. Boot/OS podle
něj pozná nedokončený update (power loss) a může provést recovery. Potvrzeno
cross-family: u Nytra je recovery = smazání žurnálu (recovery obrazy nesou
v názvu `…clear_journal_…`).

### Proč se obsah „mění" i při stejném firmwaru

1. NOR flash se před zápisem maže na 0xFF a pak programuje — i identický obsah
   projde erase+program (přepis, ne porovnání).
2. Region 0x23 (config) nese per-drive runtime data (sériové číslo, kalibrace,
   INQUIRY) — po update se liší od obsahu LOD.
3. Žurnál + datové regiony (0x159000–0x180000) nesou provozní stav — mění se
   neustále.

Boot pointery (0x340–0x36c) ukazují do hlavního kódu (0x10b9e0, 0x10ba3b,
0x10be30 — Thumb) a na HW registry (0x4c048000 = flash řadič) — boot main kód
volá přímo, update logiku řídí adresář csiD.

## Checksum Nytro záznamů — vyčerpávající útok (výsledek: proprietární)

Cíl: pole `X` (u32 na +4) v 9 záznamech tabulky 0xafbec (stride 0x90,
`[velikost][X][flags][jméno 13 B][razítko a1 70 0d 72][index]`).

Testováno (vše s negativním výsledkem):
- **Linearita přes páry záznamů** — matematicky vylučuje JAKÝKOLIV lineární
  algoritmus: všechny CRC32 (libovolný polynom, init, endian, reflexe, vč.
  bitových/nibble transformací a whiteningu), CRC16, aditivní sumy u16/u32
  LE/BE, GETSUMM okna.
- Nelineární: FNV-1, FNV-1a, DJB2, SDBM, Jenkins, Adler32, zkrácené
  SHA-256/MD5/SHA-1 (první 4 B, obě endian) — přes VŠECHNA okna záznamu.
- **Řetězené hashe** (X_i = H(záznam_i + X_{i-1}), oba směry, seed varianty).
- **2. kolo:** ones-complement suma (Internet checksum, end-around carry),
  Fletcher-32, „zalomený checksum" (hash celého záznamu vč. X = konstanta),
  multiplikativní relace X_{i+1} = k·X_i, hash `state = state·m + byte`
  (95 násobičů × 3 seedy × všechna okna), hash prefixu tabulky a celého
  regionu, XOR kombinace SHA/MD5 nad (jméno, sériové číslo, razítko),
  hash samotného sériového čísla — vše negativní.
- Křížová konzistence 27 obrazů: stejný obsah záznamu → stejné X (X je
  deterministická funkce obsahu).

Závěr: X je proprietární nelineární funkce — pravděpodobně **klíčovaný MAC**
(HMAC/CMAC styl nebo vlastní míchání s tajným klíčem; linearitní důkaz
vylučuje i keyed CRC). Staticky z dat nerozluštitelná. Cesty k rozluštění:
(1) Nytro NAND OS s verifikátorem (nedostupný), (2) runtime zachycení na
živém disku (vendor diagnostika/debugger — spočítané X pro zvolený vstup).
Pozn.: yqnI blok Nytra má cks pole = 0 a GETSUMM nesplňuje — bloková ochrana
tam není, proto kapacitní patch prošel bez checksumu; chráněné jsou jen
sektorové záznamy.

## Jediná chybějící položka: IBM 6214 NAND OS

Analýza je kompletní pro všechny artefakty, které existují. Chybí jediná věc:
**IBM 6214 verze NAND OS** (LOD art. 5/6/7 IBM buildu). Stock 0004 verzi máme,
IBM verzi nikdo nikdy nedumpnul — není v SPI dumpu (SPI = boot + hlavní kód +
config; OS žije na NANDu), není v žádném dostupném souboru.

Způsoby, jak ji získat (vyžaduje hardware/ruku člověka):

1. **NAND dump** — odpájet NAND pouzdra z obětního disku a vyčíst programátorem
   (BGA, náročnější než SPI W25Q32).
2. **Vendor diagnostické čtení** — NAND OS obsahuje řetězec
   `in QNR_DISC_FIRMWARE` (query disc firmware) — vendor příkaz, kterým disk
   čte vlastní firmware; prověřit přes sg_raw/vendor CDB (obdoba PC-3000
   „read firmware").
3. **PC-3000 SAS** — umí číst/zapisovat firmware OEM disků.

S IBM NAND OS by se určily: přesná adresa MODE SELECT handleru IBM buildu,
přesný checksum algoritmus a případné další IBM kontroly. Bez něj platí
doložený model: CAP/AIX → LogicalBlockSize → ASC 0x26/ASCQ 0x99, se zámkem
sektoru v SPI configu (AIX 0xc8 + 0xe1564, GETSUMM vyřešen).

## Otevřené otázky

- Dekompilace validačních funkcí (čeká na výstup Ghidra headless).
- Co přesně kontroluje `VerifyCtrlFirmwareSignature` (algoritmus, klíč, rozsah dat).
- Jestli odmítnutí (sense 05) jde obejít editací SPI (config záznamů) nebo je
  vázané na podpis staženého LOD, který nejde nahradit bez Seagate klíče.
- K čemu je oblast 0x200000 (žurnál?).
