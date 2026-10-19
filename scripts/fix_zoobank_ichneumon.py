"""
Resolve the ZooBank-imported "Ichneumon X" rows.

The ZooBank import filed every act with the original combination Ichneumon X
as a valid species of Ichneumon, so ~150 early names (most of Linnaeus 1758,
in his typography: ſ, æ, capitals) sat beside the rows they duplicate, and
non-ichneumonids came in with them. Each row was matched to Taxapad's
original combination ("Ichneumon x Author Year") and through Taxapad's taxon
id to the ichdb row:

  MERGE   -> the valid ichdb species; ZooBank LSID copied over (or noted if
             the kept row has its own); combinations and citations moved.
  SYN     -> a name ichdb holds as a synonym; row deleted, LSID in the log.
  NON     -> not Ichneumonidae (Taxapad "Non-Ichneumonidae" or a braconid,
             chalcid, stephanid, pelecinid genus); deleted.
  CLASH   -> Ichneumon tenuicornis Gravenhorst, 1829 is valid in Taxapad as
             Platylabus tenuicornis (taxon 26388), but ichdb allows one
             Platylabus tenuicornis and holds Cresson's 1868 name. Deleted,
             with the clash noted on Cresson's row.

Left as they are: Kittel 2016 replacement names and Riedel 2020 new species,
which are genuine Ichneumon names.

    python3 scripts/fix_zoobank_ichneumon.py --dry-run
    python3 scripts/fix_zoobank_ichneumon.py --apply
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from db import connect
from reclassify import _log_change

MERGE = {131063: 8632, 131064: 7818, 131065: 13792, 131067: 22470, 131069: 2162, 131072: 14313, 131077: 16626,
         131079: 21794, 131080: 1048, 131084: 13211, 131086: 14876, 131088: 14092, 131089: 14520, 131090: 15963,
         131094: 346, 131095: 16353, 131096: 12404, 131098: 25093, 131100: 15796, 131103: 3163, 131104: 16354,
         131105: 8621, 131106: 2, 131107: 14269, 131108: 11418, 131110: 244, 131112: 14966, 131119: 10177,
         131120: 2200, 131121: 14399, 131122: 17200, 131124: 13596, 131125: 10954, 131128: 12078, 131138: 21290,
         131139: 5988, 131140: 6451, 131141: 17295, 131142: 21509, 131143: 7690, 131146: 25203, 131149: 8695,
         131154: 14414, 131155: 12580, 131156: 10910, 131157: 13663, 131160: 11216, 131161: 14420, 131162: 16257,
         131163: 20359, 131164: 5931, 131166: 21430, 131169: 10073, 131172: 4721, 131173: 14430, 131174: 8905,
         131177: 19033, 131178: 17233, 131179: 16514, 131181: 18077, 131183: 13829, 131187: 10971, 131190: 13926,
         131191: 9030, 131192: 23080, 131193: 23080, 131195: 13604, 131200: 4914, 131201: 4049, 131204: 15387,
         131206: 20032, 131207: 14455, 131209: 8820, 131211: 21473, 131212: 25076, 131214: 24997, 131217: 1713,
         131222: 21571, 131224: 15424, 131225: 16367, 131226: 13349, 131231: 89, 131233: 6628, 131234: 13737,
         131235: 22451, 131239: 14189, 131241: 24079, 131242: 2138, 131243: 5496, 131244: 10225}
# 131193 is "perſvaſorius", ZooBank's second act for persuasorius.
SYN = {131055: 7111, 131062: 21, 131071: 485, 131083: 105009, 131115: 97, 131116: 9453, 131133: 5504,
       131144: 9400, 131145: 10242, 131167: 6122, 131180: 7390, 131182: 5286, 131198: 2625, 131238: 717}
# 131055 rufiventris has no author or year in ZooBank; Ichneumon rufiventris Brullé is the only one.
# 131133 gravenhorstii Guérin 1831 is Taxapad's Guérin-Ménéville 1830.
NON = {131059: "Aphidius (Braconidae)", 131060: "Non-Ichneumonidae", 131061: "Non-Ichneumonidae",
       131066: "Non-Ichneumonidae", 131068: "Non-Ichneumonidae", 131070: "Non-Ichneumonidae",
       131075: "Bassus (Braconidae)", 131076: "Non-Ichneumonidae", 131081: "Dinocampus (Braconidae)",
       131082: "Non-Ichneumonidae", 131085: "Non-Ichneumonidae", 131091: "Non-Ichneumonidae",
       131093: "Non-Ichneumonidae", 131097: "Atanycolus (Braconidae)", 131099: "Cremnops (Braconidae)",
       131109: "Spathius (Braconidae)", 131111: "Charmon (Braconidae)", 131123: "not in Taxapad; probably "
       "Ichneumon fuscator Fabricius, 1793, infrasubspecific under Echthromorpha agrestoria",
       131126: "Non-Ichneumonidae", 131127: "Non-Ichneumonidae", 131129: "Microgaster (Braconidae)",
       131130: "Cotesia (Braconidae)", 131134: "Non-Ichneumonidae", 131136: "Spathius (Braconidae)",
       131137: "Iphiaulax (Braconidae)", 131147: "Sigalphus (Braconidae)", 131148: "Non-Ichneumonidae",
       131151: "Non-Ichneumonidae", 131152: "Non-Ichneumonidae", 131158: "Non-Ichneumonidae",
       131159: "Non-Ichneumonidae", 131165: "Alysia (Braconidae)", 131171: "Bracon (Braconidae)",
       131176: "Non-Ichneumonidae", 131184: "Chelonus (Braconidae)", 131186: "Non-Ichneumonidae",
       131188: "Non-Ichneumonidae", 131189: "Meteorus (Braconidae)", 131196: "Non-Ichneumonidae",
       131197: "Pelecinus polyturator (Pelecinidae)", 131202: "Non-Ichneumonidae", 131203: "Non-Ichneumonidae",
       131205: "Non-Ichneumonidae", 131210: "Macrocentrus (Braconidae)", 131213: "Helconidea (Braconidae)",
       131215: "Lestricus (Pteromalidae)", 131216: "Stephanus (Stephanidae)", 131221: "Non-Ichneumonidae",
       131223: "Microgaster subcutaneus (Braconidae); ZooBank spells it Subeutaneus",
       131232: "Alysia (Braconidae)"}
CLASH = {131230: 17276}
OTHER_DEPENDENTS = (("distributions", "species_id"), ("species_type_data", "species_id"),
                    ("host_records", "parasitoid_species_id"), ("monograph_treatments", "linked_species_id"),
                    ("key_couplets", "result_species_id"), ("subspecies", "species_id"),
                    ("species_synonyms", "valid_species_id"), ("pensoft_treatments", "linked_species_id"))


def row(cur, sid):
    r = cur.execute("SELECT epithet, author, year, source_id, zoobank_lsid FROM species WHERE id = ?", (sid,)).fetchone()
    return dict(zip(("epithet", "author", "year", "source_id", "zoobank_lsid"), r)) if r else None


def check(cur, sid, allow_moves=False):
    for table, col in OTHER_DEPENDENTS:
        if cur.execute(f"SELECT 1 FROM {table} WHERE {col} = ?", (sid,)).fetchone():
            raise SystemExit(f"species {sid} has rows in {table}")
    if not allow_moves and (
            cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ?", (sid,)).fetchone()
            or cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ?",
                           (sid,)).fetchone()):
        raise SystemExit(f"species {sid} has combinations or citations")


def add_note(cur, sid, note):
    old = cur.execute("SELECT notes FROM species WHERE id = ?", (sid,)).fetchone()[0]
    if not (old and note in old):
        cur.execute("UPDATE species SET notes = ? WHERE id = ?", (f"{old} {note}" if old else note, sid))


def delete(cur, sid, old, note):
    cur.execute("DELETE FROM species_combinations WHERE species_id = ?", (sid,))
    cur.execute("DELETE FROM record_sources WHERE table_name = 'species' AND record_id = ?", (sid,))
    cur.execute("DELETE FROM species WHERE id = ?", (sid,))
    _log_change(cur, "species", sid, "delete", old, None, old["source_id"], note)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true")
    g.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = connect()
    cur = conn.cursor()
    counts = dict(merge=0, syn=0, non=0, clash=0)
    try:
        for bad, keep in MERGE.items():
            old = row(cur, bad)
            if not old:
                continue
            check(cur, bad, allow_moves=True)
            counts["merge"] += 1
            kept_lsid = cur.execute("SELECT zoobank_lsid FROM species WHERE id = ?", (keep,)).fetchone()[0]
            if not args.apply:
                continue
            if not kept_lsid:
                cur.execute("UPDATE species SET zoobank_lsid = ? WHERE id = ?", (old["zoobank_lsid"], keep))
            elif kept_lsid != old["zoobank_lsid"]:
                add_note(cur, keep, f"ZooBank also holds act {old['zoobank_lsid']} for this name.")
            for cid, genus in cur.execute("SELECT id, genus_name FROM species_combinations WHERE species_id = ?",
                                          (bad,)).fetchall():
                if not cur.execute("SELECT 1 FROM species_combinations WHERE species_id = ? AND genus_name = ?",
                                   (keep, genus)).fetchone():
                    cur.execute("UPDATE species_combinations SET species_id = ? WHERE id = ?", (keep, cid))
            for rs_id, src in cur.execute("SELECT id, source_id FROM record_sources WHERE table_name = 'species' "
                                          "AND record_id = ?", (bad,)).fetchall():
                if not cur.execute("SELECT 1 FROM record_sources WHERE table_name = 'species' AND record_id = ? "
                                   "AND source_id = ?", (keep, src)).fetchone():
                    cur.execute("UPDATE record_sources SET record_id = ? WHERE id = ?", (keep, rs_id))
            delete(cur, bad, old, f"ZooBank original combination; duplicate of species {keep}")

        for bad, syn_id in SYN.items():
            old = row(cur, bad)
            if not old:
                continue
            check(cur, bad)
            counts["syn"] += 1
            if args.apply:
                delete(cur, bad, old, f"ZooBank original combination; ichdb holds it as synonym {syn_id}")

        for bad, why in NON.items():
            old = row(cur, bad)
            if not old:
                continue
            check(cur, bad)
            counts["non"] += 1
            if args.apply:
                delete(cur, bad, old, f"ZooBank Ichneumon act for a non-ichneumonid name: {why}")

        for sid, other in CLASH.items():
            old = row(cur, sid)
            if not old:
                continue
            check(cur, sid)
            counts["clash"] += 1
            if args.apply:
                add_note(cur, other, "Taxapad also lists Platylabus tenuicornis (Gravenhorst, 1829), originally "
                                     "Ichneumon (taxon 26388); not held in ichdb.")
                delete(cur, sid, old, f"Platylabus tenuicornis Gravenhorst clashes with species {other}")

        print(f"  merged {counts['merge']}, synonym duplicates deleted {counts['syn']}, "
              f"non-ichneumonids deleted {counts['non']}, homonym clash deleted {counts['clash']}")
        if args.apply:
            conn.commit()
            print("Applied.")
        else:
            conn.rollback()
            print("Dry run; nothing written.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
