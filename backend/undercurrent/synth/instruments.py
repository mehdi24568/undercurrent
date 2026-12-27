"""Synthetic sources beyond the loan system: identifiers, FX, securities, contingent facilities, guarantees,
collateral valuations, derivatives and (illustrative) tokenised holdings.

Everything here is fictional and machine-generated. Each block draws from its own random stream, so adding a source
never changes the loan, fund or borrower-reporting data (and therefore never changes the credit-model data).

Identifiers cannot be mistaken for real ones: LEI-shaped codes start with ``SYNT``, ISIN-shaped codes use the
user-assigned prefix ``ZZ``, and ledger addresses are written ``demo:…`` on a network called ``illustrative-ledger``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from .calendar import AS_OF, KNOWLEDGE_DATE, PERIODS, T, add_days, maturity_in_force, period_end
from .names import NameFactory, variant

if TYPE_CHECKING:
    from .world import World

BANK_KEY = "BANK"
CCY_OF = {"GB": "GBP", "DE": "EUR", "FR": "EUR", "NL": "EUR", "CA": "CAD"}
FX_START = {"EUR": 1.16, "GBP": 1.33, "CAD": 0.77}
STREETS = ["Foundry Lane", "Harbour Road", "Mill Street", "Station Square", "Granary Walk", "Kiln Row", "Orchard Way",
           "Quayside", "Exchange Place", "Weaver Street", "Lantern Court", "Ropewalk", "Tannery Yard", "Observatory Road"]
OTHER_PARTIES = [  # code, name, kind, country
    ("INS1", "Tarnbrook Credit Insurance", "insurer", "GB"),
    ("INS2", "Osterfeld Kreditversicherung", "insurer", "DE"),
    ("TOK1", "Corvane Digital Securities", "token_issuer", "LU"),
    ("TOK2", "Brantmere Tokenised Credit Fund", "token_issuer", "LU"),
    ("TOK3", "Ellermoor Tokenised Treasury Fund", "token_issuer", "IE"),
    ("STB1", "Pellworth Digital Dollar Ltd", "stablecoin_issuer", "GB"),
    ("CUS1", "Hawksmere Digital Custody", "custodian", "GB"),
    ("PRO1", "Tidepool Lending Protocol", "protocol", ""),
]
HAIRCUTS = {"receivables": 0.20, "inventory": 0.40, "real_estate": 0.30, "equipment": 0.40, "all_assets": 0.40, "cash": 0.0}


def synthetic_lei(seq: int) -> str:
    """20 characters, prefix SYNT (never issued), with valid ISO 7064 MOD 97-10 check digits."""
    body = f"SYNT00{seq:012d}"
    num = int("".join(str(int(c, 36)) for c in body + "00"))
    return f"{body}{98 - num % 97:02d}"


def synthetic_isin(seq: int) -> str:
    """12 characters, prefix ZZ (not a country), with a valid Luhn check digit."""
    body = f"ZZ{seq:09d}"
    digits = "".join(str(int(c, 36)) for c in body)
    tot = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 == 0 else 1)
        tot += n // 10 + n % 10
    return f"{body}{(10 - tot % 10) % 10}"


class InstrumentSources:
    def __init__(self, world: World, raw_dir: Path, truth_dir: Path, truth_names: list[dict]):
        self.w, self.b = world, world.b
        self.raw, self.truth_dir = raw_dir, truth_dir
        self.truth = truth_names
        self.groups = self.b.groups
        self.ent = {e["ref"]: (g, e) for g in self.groups for e in g.entities}
        self.names: dict[tuple[str, str], str] = {}
        self.used_names = set(self.b.names.used)
        self.address: dict[str, str] = {}
        self.lei: dict[str, str] = {}
        self.extra: list[dict] = []  # registry records added by this module

    def rng(self, stream: int) -> np.random.Generator:
        return np.random.default_rng([self.b.seed, stream])

    def _name(self, source: str, ref: str, rng: np.random.Generator, intensity: float) -> str:
        key = (source, ref)
        if key not in self.names:
            e = self.ent[ref][1] if ref in self.ent else next(x for x in self.extra if x["ref"] == ref)
            self.names[key] = variant(e["name"], e["legal_form"], rng, intensity)
            self.truth.append(dict(source=source, raw_name=self.names[key], true_ref=ref))
        return self.names[key]

    def _alive(self, g, t: int, tail: int = 3) -> bool:
        return t >= max(g.t0, 0) and (g.default_t is None or t <= g.default_t + tail)

    # ----------------------------------------------------------- registry extras
    def registry_extras(self) -> list[dict]:
        """Records that name matching alone cannot place in the right group.

        * *superseded registrations*: the same company re-registered under a new number and trade name;
        * *orphan financing vehicles*: an issuing company whose parent is missing from the registry extract.
        """
        rng = self.rng(7101)
        from .names import SECTOR_WORDS
        pool = [g for g in self.groups if not g.showcase and not g.hidden and g.default_t is None and g.t0 <= 10]
        pick = [pool[int(i)] for i in rng.choice(len(pool), size=min(10, len(pool)), replace=False)]
        dup = []
        seq = 900000
        for i, g in enumerate(pick):
            opco = next(e for e in g.entities if e["ref"] == g.opco_ref)
            seq += int(rng.integers(3, 40))
            if i < 4:
                words = [w for w in SECTOR_WORDS[g.sector] if f"{g.root} {w}" not in {e["name"] for e in g.entities}]
                rec = dict(ref=f"SYN-{g.country}-{seq}", name=f"{g.root} {words[int(rng.integers(0, len(words)))]}", legal_form=opco["legal_form"],
                           country=g.country, city=opco["city"], parent_ref="", ownership_pct="", entity_type="operating",
                           incorporated=opco["incorporated"], status="superseded")
                kind = "superseded_registration"
            else:
                rec = dict(ref=f"SYN-NL-{seq}", name=f"{g.root} Finance", legal_form="B.V.", country="NL", city="Amsterdam", parent_ref="",
                           ownership_pct="", entity_type="financing", incorporated=int(rng.integers(2012, 2023)), status="active")
                kind = "orphan_financing_vehicle"
            self.extra.append(dict(rec, survivor_ref=g.opco_ref, kind=kind, group=g))
            dup.append(dict(survivor_ref=g.opco_ref, duplicate_ref=rec["ref"], kind=kind))
        self.w._write_csv(self.truth_dir / "duplicates_truth.csv", dup, ["survivor_ref", "duplicate_ref", "kind"])
        return self.extra

    def identifiers(self) -> None:
        rng = self.rng(7102)
        rows = []
        seq = 1000
        for ref, (_g, e) in self.ent.items():
            seq += int(rng.integers(1, 9))
            self.address[ref] = f"{int(rng.integers(1, 240))} {STREETS[int(rng.integers(0, len(STREETS)))]}, {e['city']}"
            if rng.random() < 0.88:
                self.lei[ref] = synthetic_lei(seq)
        for x in self.extra:  # same registered address as the group's operating company
            self.address[x["ref"]] = self.address[x["survivor_ref"]] if x["kind"] == "superseded_registration" else \
                f"c/o {self.address[x['survivor_ref']]}"
        for ref, a in self.address.items():
            rows.append(dict(registration_no=ref, scheme="address", value=a, valid_from="", valid_to=""))
            if ref in self.lei:
                rows.append(dict(registration_no=ref, scheme="lei", value=self.lei[ref], valid_from="", valid_to=""))
        self.w._write_csv(self.raw / "registry" / "identifiers.csv", rows, ["registration_no", "scheme", "value", "valid_from", "valid_to"])
        self.w._write_csv(self.raw / "reference" / "other_parties.csv", [dict(party_code=c, party_name=n, kind=k, country=co) for c, n, k, co in OTHER_PARTIES],
                          ["party_code", "party_name", "kind", "country"])

    # ----------------------------------------------------------- FX
    def fx(self) -> None:
        rng = self.rng(7103)
        self.rate: dict[tuple[str, int], float] = {}
        rows = []
        for ccy, x0 in FX_START.items():
            x = x0
            for t in range(T):
                if t:
                    x *= float(np.exp(rng.normal(0, 0.028) - 0.12 * np.log(x / x0)))
                self.rate[(ccy, t)] = round(x, 4)
                rows.append(dict(period=PERIODS[t], currency=ccy, usd_per_unit=round(x, 4)))
        self.w._write_csv(self.raw / "market" / "fx_rates.csv", rows, ["period", "currency", "usd_per_unit"])

    def facility_currency(self) -> None:
        """Contract-currency balances. For a few facilities the loan system still uses last quarter's rate."""
        rng = self.rng(7104)
        rows, truth = [], []
        self.fac_ccy: dict[str, str] = {}
        cands = [f for f in self.b.facilities if f.holders.get(BANK_KEY, 0) > 0 and self.ent[f.borrower_ref][1]["country"] in CCY_OF]
        live = [f for f in cands if (T - 1) in f.history and self._alive(self.groups[f.gid], T - 1)]
        stale = {live[int(i)].fid for i in rng.choice(len(live), size=min(5, len(live)), replace=False)} if live else set()
        for f in cands:
            g = self.groups[f.gid]
            if f.fid not in stale and rng.random() > 0.7:
                continue
            ccy = CCY_OF[self.ent[f.borrower_ref][1]["country"]]
            self.fac_ccy[f.fid] = ccy
            share = f.holders[BANK_KEY]
            for t in sorted(f.history):
                if t < f.visible_from or not self._alive(g, t):
                    continue
                booked = self.rate[(ccy, t - 1)] if (f.fid in stale and t == T - 1) else self.rate[(ccy, t)]
                commit, drawn = round(f.commit_history.get(t, f.commitment) * share, 3), round(f.history[t] * share, 3)
                rows.append(dict(facility_id=f.fid, as_of=PERIODS[t], currency=ccy, commitment_ccy_m=round(commit / booked, 5),
                                 drawn_ccy_m=round(drawn / booked, 5), booked_rate=booked))
            if f.fid in stale:
                truth.append(dict(facility_id=f.fid, period=AS_OF, issue="stale_fx_rate"))
        self.w._write_csv(self.raw / "loan_system" / "facility_currency.csv", rows,
                          ["facility_id", "as_of", "currency", "commitment_ccy_m", "drawn_ccy_m", "booked_rate"])
        self.w._write_csv(self.truth_dir / "fx_breaks_truth.csv", truth, ["facility_id", "period", "issue"])

    # ----------------------------------------------------------- treasury bonds
    def securities(self) -> None:
        rng = self.rng(7105)
        notes = [f for f in self.b.facilities if f.ftype == "NOTES"]
        vehicle = {x["group"].gid: x for x in self.extra if x["kind"] == "orphan_financing_vehicle"}
        sec, pos = [], []
        self.bonds: list[dict] = []
        k = 0
        order = sorted(notes, key=lambda f: f.fid)
        for f in order:
            g = self.groups[f.gid]
            if rng.random() > 0.34:
                continue
            k += 1
            t0 = max(f.visible_from, int(rng.integers(8, 28)))
            if not self._alive(g, t0) or t0 not in f.history:
                continue
            ref = vehicle[g.gid]["ref"] if g.gid in vehicle else f.borrower_ref
            self._bond(k, g, ref, f.fixed_rate, f.maturity_year, max(f.history.values()), float(rng.uniform(0.03, 0.14)), t0, f, rng, sec, pos)
        # financing vehicles without modelled notes: small private placements
        for x in vehicle.values():
            if any(b["issuer_ref"] == x["ref"] for b in self.bonds):
                continue
            k += 1
            g = x["group"]
            self._bond(k, g, x["ref"], g.fixed_rate, 2030, 0.25 * g.lev0 * g.rev0 * g.margin, float(rng.uniform(0.08, 0.2)),
                       int(rng.integers(12, 26)), None, rng, sec, pos)
        self.w._write_csv(self.raw / "treasury" / "securities.csv", sec, list(sec[0].keys()))
        self.w._write_csv(self.raw / "treasury" / "positions.csv", pos, list(pos[0].keys()))

    def _bond(self, k, g, ref, coupon, year, size, share, t0, fac, rng, sec, pos) -> None:
        isin = synthetic_isin(710000 + k * 17)
        rec = self.ent[ref][1] if ref in self.ent else next(x for x in self.extra if x["ref"] == ref)
        ccy = CCY_OF.get(rec["country"], "USD") if rng.random() < 0.6 else "USD"
        name = self._name("treasury", ref, rng, 0.45)
        fx0 = self.rate.get((ccy, t0), 1.0)
        nominal = round(min(size * share, 60.0) / fx0, 2)
        year = int(maturity_in_force(year, PERIODS[T - 1])[:4])  # a bond still held at the reporting date has not matured
        sec.append(dict(security_id=isin, security_name=f"{rec['name']} {coupon * 100:.2f}% {year}", issuer_name=name, issuer_country=rec["country"],
                        issuer_lei=self.lei.get(ref, "") if rng.random() < 0.6 else "", security_type="Senior unsecured notes", currency=ccy,
                        coupon_pct=round(coupon * 100, 3), maturity=f"{year}-06-30"))
        self.bonds.append(dict(isin=isin, issuer_ref=ref, gid=g.gid, ccy=ccy, nominal=nominal, t0=t0))
        px = 100.0
        for t in range(t0, T):
            if not self._alive(g, t):
                break
            dflt = g.default_t is not None and t >= g.default_t
            px = float(np.clip(px + rng.normal(0, 1.1) - 0.08 * (px - 98), 60, 108)) if not dflt else float(np.clip(38 + rng.normal(0, 4), 15, 60))
            pos.append(dict(as_of=PERIODS[t], security_id=isin, nominal_ccy_m=nominal, clean_price=round(px, 3),
                            carrying_usd_m=round(nominal * px / 100 * self.rate.get((ccy, t), 1.0), 4), status="default" if dflt else "performing"))

    # ----------------------------------------------------------- contingent facilities
    def contingents(self) -> None:
        rng = self.rng(7106)
        rows = []
        ours = [g for g in self.groups if g.bank_direct and self._alive(g, T - 1) and not g.showcase]
        chosen = [ours[int(i)] for i in rng.choice(len(ours), size=min(46, len(ours)), replace=False)]
        items = [(g, str(rng.choice([e["ref"] for e in g.entities if e["entity_type"] == "operating"]))) for g in chosen]
        sc = self.groups[0]
        items.append((sc, next(e["ref"] for e in sc.entities if e["name"] == "Varrow Filtration")))  # a subsidiary outside the loan system
        nf = NameFactory(self.rng(7107))
        nf.used |= self.used_names
        outsiders = []
        for _ in range(12):  # applicants that are not in the registry: the right answer is "no match"
            c = str(rng.choice(["US", "GB", "DE", "CA"]))
            base, form = nf.company(str(rng.choice(["IND", "TRL", "FNB", "BLD"])), c)
            outsiders.append((f"{base} {form}", c))
        kinds = [("standby_letter_of_credit", 0.45), ("performance_guarantee", 0.35), ("documentary_credit", 0.20)]
        n = 0
        for g, ref in items:
            n += 1
            show = g.showcase
            kind = "standby_letter_of_credit" if show else str(rng.choice([k for k, _ in kinds], p=[p for _, p in kinds]))
            e = self.ent[ref][1]
            amt = 24.0 if show else round(float(np.clip(g.rev0 * rng.uniform(0.004, 0.03), 1.0, 45.0)), 1)
            t0 = int(rng.integers(max(max(g.t0, 0), 16), 31)) if not show else 28
            nm = self._name("trade_finance", ref, rng, 0.55)
            for t in range(t0, T):
                rows.append(self._contingent(n, t, nm, e["country"], kind, amt, self.address.get(ref, "") if rng.random() < 0.5 or show else ""))
        for nm, c in outsiders:
            n += 1
            self.truth.append(dict(source="trade_finance", raw_name=nm, true_ref=""))
            amt = round(float(rng.uniform(1.0, 9.0)), 1)
            for t in range(int(rng.integers(26, 34)), T):
                rows.append(self._contingent(n, t, nm, c, "documentary_credit", amt, ""))
        self.w._write_csv(self.raw / "trade_finance" / "contingent_facilities.csv", rows, list(rows[0].keys()))

    @staticmethod
    def _contingent(n, t, name, country, kind, amt, address) -> dict:
        return dict(as_of=PERIODS[t], instrument_id=f"CTG-{5000 + n * 7}", applicant_name=name, applicant_country=country, applicant_address=address,
                    instrument_type=kind, currency="USD", amount_ccy_m=amt, expiry=add_days(period_end(AS_OF), 90 + (n * 37) % 600), status="performing")

    # ----------------------------------------------------------- derivatives
    def derivatives(self) -> None:
        rng = self.rng(7108)
        rows = []
        ours = [g for g in self.groups if g.bank_direct and self._alive(g, T - 1) and not g.showcase and g.floating > 0.5]
        chosen = [self.groups[0]] + [ours[int(i)] for i in rng.choice(len(ours), size=min(30, len(ours)), replace=False)]
        for n, g in enumerate(chosen, 1):
            nm = self._name("derivatives", g.opco_ref, rng, 0.4)
            notional = round(float(np.clip(g.rev0 * g.margin * g.lev0 * 0.35, 5, 260)), 1)
            csa = rng.random() < 0.45
            for t in range(max(max(g.t0, 0), 20), T):
                if not self._alive(g, t, 0):
                    break
                net = notional * float(rng.normal(0.004, 0.012))
                neg = abs(notional * float(rng.normal(0.004, 0.003)))
                posi = max(0.0, net + neg)
                coll = round(max(0.0, posi - neg) * 0.8, 3) if csa else 0.0
                rows.append(dict(as_of=PERIODS[t], netting_set_id=f"NET-{300 + n * 3}", counterparty_name=nm, counterparty_country=g.country,
                                 agreement="Master agreement with close-out netting", product="Interest-rate swaps", currency="USD",
                                 notional_usd_m=notional, positive_mtm_usd_m=round(posi, 3), negative_mtm_usd_m=round(neg, 3),
                                 collateral_held_usd_m=coll, status="performing"))
        self.w._write_csv(self.raw / "derivatives" / "netting_sets.csv", rows, list(rows[0].keys()))

    # ----------------------------------------------------------- guarantees received and collateral
    def _our_live_facilities(self) -> list:
        return [f for f in self.b.facilities if f.holders.get(BANK_KEY, 0) > 0 and (T - 1) in f.history and f.visible_from <= T - 1
                and self._alive(self.groups[f.gid], T - 1)]

    def guarantees(self) -> None:
        rng = self.rng(7109)
        live = self._our_live_facilities()
        chosen = [live[int(i)] for i in rng.choice(len(live), size=min(38, len(live)), replace=False)]
        banks = [v for v in self.b.lenders.values() if v["kind"] == "bank" and v["key"] != BANK_KEY]
        rows = []
        big = [g for g in self.groups if g.default_t is None and g.rev0 > 700 and not g.showcase]
        for n, f in enumerate(chosen, 1):
            g = self.groups[f.gid]
            u = rng.random()
            commit = f.commit_history.get(T - 1, f.commitment) * f.holders[BANK_KEY]
            cover = float(rng.choice([0.5, 0.75, 1.0]))
            vt = add_days(period_end(AS_OF), int(rng.integers(120, 1100))) if rng.random() > 0.15 else add_days(period_end(AS_OF), -int(rng.integers(20, 200)))
            row = dict(guarantee_ref=f"GTY-{800 + n * 3}", facility_id=f.fid, coverage_pct=cover, cap_usd_m=round(commit * cover, 3),
                       valid_from=period_end(PERIODS[max(f.visible_from, 12)]), valid_to=vt, legal_opinion="Y" if rng.random() < 0.8 else "N")
            if u < 0.34 and g.top_ref != f.borrower_ref:
                e = self.ent[g.top_ref][1]
                row |= dict(guarantor_name=self._name("guarantees", g.top_ref, rng, 0.4), guarantor_country=e["country"],
                            guarantor_address=self.address[g.top_ref], guarantee_type="parent_company")
            elif u < 0.62:
                p = banks[int(rng.integers(0, len(banks)))]
                row |= dict(guarantor_name=p["name"], guarantor_country=p["country"], guarantor_address="", guarantee_type="bank_guarantee")
            elif u < 0.80:
                p = OTHER_PARTIES[int(rng.integers(0, 2))]
                row |= dict(guarantor_name=p[1], guarantor_country=p[3], guarantor_address="", guarantee_type="credit_insurance")
            else:
                h = big[int(rng.integers(0, len(big)))]
                if h.gid == g.gid:
                    continue
                row |= dict(guarantor_name=self._name("guarantees", h.opco_ref, rng, 0.4), guarantor_country=h.country,
                            guarantor_address=self.address[h.opco_ref], guarantee_type="third_party_corporate")
            rows.append(row)
        cols = ["guarantee_ref", "facility_id", "guarantor_name", "guarantor_country", "guarantor_address", "guarantee_type", "coverage_pct",
                "cap_usd_m", "valid_from", "valid_to", "legal_opinion"]
        self.w._write_csv(self.raw / "guarantees" / "received.csv", rows, cols)

    def collateral(self) -> None:
        """One pool per borrower group: every secured facility of ours points at the same assets."""
        rng = self.rng(7110)
        by_group: dict[int, list] = {}
        for f in self._our_live_facilities():
            if f.seniority != "UNS":
                by_group.setdefault(f.gid, []).append(f)
        pools, links = [], []
        for i, (gid, facs) in enumerate(sorted(by_group.items()), 1):
            g = self.groups[gid]
            if not g.showcase and rng.random() > 0.72:
                continue  # legally secured, but no valuation on file: shown as "secured, not valued"
            typ = "receivables" if g.showcase else str(rng.choice(list(HAIRCUTS)[:5], p=[0.2, 0.15, 0.15, 0.15, 0.35]))
            claim = sum(f.commit_history.get(T - 1, f.commitment) * f.holders[BANK_KEY] for f in facs)
            value = 150.0 if g.showcase else round(claim * float(rng.uniform(0.35, 1.9)), 1)
            age = 40 if g.showcase else int(rng.integers(20, 330)) if rng.random() < 0.82 else int(rng.integers(400, 900))
            ref = f"POOL-{100 + i}"
            pools.append(dict(pool_ref=ref, collateral_type=typ, description=f"{typ.replace('_', ' ').capitalize()} of {g.display} group (value attributable to our facilities)",
                              value_usd_m=value, haircut=HAIRCUTS[typ], valuation_date=add_days(period_end(AS_OF), -age),
                              valuation_basis="Receivables ageing supplied by the borrower; receivables sold to third parties not deducted" if g.showcase
                              else str(rng.choice(["External appraisal", "Internal desk review", "Borrowing-base certificate"]))))
            for f in facs:
                links.append(dict(pool_ref=ref, facility_id=f.fid, rank=0 if "super senior" in f.collateral.lower() else 1))
        self.w._write_csv(self.raw / "collateral" / "pools.csv", pools, list(pools[0].keys()))
        self.w._write_csv(self.raw / "collateral" / "pool_links.csv", links, list(links[0].keys()))

    # ----------------------------------------------------------- tokenised holdings (illustrative)
    def digital_assets(self) -> None:
        rng = self.rng(7111)
        bond = next((b for b in self.bonds if b["ccy"] == "USD" and b["issuer_ref"] in self.ent and self._alive(self.groups[b["gid"]], T - 1)
                     and self.groups[b["gid"]].default_t is None), self.bonds[0])
        ins = [
            dict(instrument_id="DAI-NOTE-1", name="Tokenised registration of a senior note", instrument_type="tokenised_bond", issuer_code="", represents=bond["isin"],
                 currency="USD", rights="Ledger entry mirrors a note already registered under its security identifier; no separate claim"),
            dict(instrument_id="DAI-CREDIT-1", name="Brantmere Tokenised Credit Fund, class A", instrument_type="tokenised_fund", issuer_code="TOK2", represents="",
                 currency="USD", rights="Beneficial interest in a closed-end private credit fund; transfer needs transfer-agent approval"),
            dict(instrument_id="DAI-TREAS-1", name="Ellermoor Tokenised Treasury Fund, class I", instrument_type="tokenised_fund", issuer_code="TOK3", represents="",
                 currency="USD", rights="Share of a short-dated government securities fund; daily redemption through the transfer agent"),
            dict(instrument_id="DAI-USD-1", name="Pellworth Digital Dollar", instrument_type="stablecoin", issuer_code="STB1", represents="",
                 currency="USD", rights="Redemption claim on the issuer at par, subject to its terms"),
        ]
        pos = []
        for t in range(T - 6, T):
            nav = 100 * (1 + 0.019 * (t - (T - 6)))
            pos += [dict(as_of=PERIODS[t], instrument_id="DAI-NOTE-1", quantity=round(bond["nominal"] * 1000), nominal_usd_m=bond["nominal"], carrying_usd_m=bond["nominal"]),
                    dict(as_of=PERIODS[t], instrument_id="DAI-CREDIT-1", quantity=600000, nominal_usd_m=60.0, carrying_usd_m=round(60 * nav / 100, 4)),
                    dict(as_of=PERIODS[t], instrument_id="DAI-TREAS-1", quantity=25000, nominal_usd_m=25.0, carrying_usd_m=25.0),
                    dict(as_of=PERIODS[t], instrument_id="DAI-USD-1", quantity=6500000, nominal_usd_m=6.5, carrying_usd_m=6.5)]
        w = self.w._write_csv
        w(self.raw / "digital_assets" / "instruments.csv", ins, list(ins[0].keys()))
        w(self.raw / "digital_assets" / "positions.csv", pos, list(pos[0].keys()))
        # underlying loans of the tokenised credit fund: mostly names already in the loan book
        pool = [g for g in self.groups if self._alive(g, T - 1, 1) and not g.showcase and g.structure in ("PC", "MIXED", "BANK")]
        members = [self.groups[0]] + [pool[int(i)] for i in rng.choice(len(pool), size=min(23, len(pool)), replace=False)]
        cons = []
        w0 = rng.dirichlet(np.ones(len(members)) * 4) * 420.0
        for t in range(T - 6, T):
            for g, par in zip(members, w0, strict=True):
                if not self._alive(g, t, 1):
                    continue
                dflt = g.default_t is not None and t >= g.default_t
                nm = self._name("tokenised_pool", g.opco_ref, rng, 0.6)
                cons.append(dict(as_of=PERIODS[t], instrument_id="DAI-CREDIT-1", borrower_name=nm, borrower_country=g.country, loan="First lien term loan",
                                 par_usd_m=round(float(par) if not g.showcase else 26.0, 3), mark=round(float(np.clip(99 - (45 if dflt else 0) + rng.normal(0, 1.2), 20, 101)), 2),
                                 non_accrual="Y" if dflt else "N"))
        w(self.raw / "digital_assets" / "pool_constituents.csv", cons, list(cons[0].keys()))
        obs = f"{KNOWLEDGE_DATE}T00:00:00Z"

        def addr(i: int) -> str:
            return f"demo:{int(rng.integers(16 ** 7, 16 ** 8)):08x}{i:04x}"
        a = {k: addr(i) for i, k in enumerate(["note", "credit", "treas", "usd", "custody", "treasury_wallet", "fundx", "unknown", "vault"])}
        adr = [
            dict(address=a["note"], kind="token_contract", label="Note registration contract", instrument_id="DAI-NOTE-1", party_code="TOK1", claim_class="verified_legal", method="Contract address printed in the issuer's terms (demo document)", confidence=1.0, verification="verified"),
            dict(address=a["credit"], kind="token_contract", label="Brantmere class A token", instrument_id="DAI-CREDIT-1", party_code="TOK2", claim_class="verified_legal", method="Contract address printed in the fund prospectus (demo document)", confidence=1.0, verification="verified"),
            dict(address=a["treas"], kind="token_contract", label="Ellermoor class I token", instrument_id="DAI-TREAS-1", party_code="TOK3", claim_class="verified_legal", method="Contract address printed in the fund prospectus (demo document)", confidence=1.0, verification="verified"),
            dict(address=a["usd"], kind="token_contract", label="Pellworth Digital Dollar", instrument_id="DAI-USD-1", party_code="STB1", claim_class="verified_legal", method="Contract address on the issuer's website (demo document)", confidence=1.0, verification="verified"),
            dict(address=a["custody"], kind="wallet", label="Custody account at Hawksmere", instrument_id="", party_code="CUS1", claim_class="verified_legal", method="Custody agreement and signed statement (demo document)", confidence=1.0, verification="verified"),
            dict(address=a["fundx"], kind="wallet", label="Large Brantmere holder", instrument_id="", party_code="", claim_class="third_party_attribution", method="Label from an analytics vendor (demo); not confirmed by the holder", confidence=0.7, verification="unverified"),
            dict(address=a["unknown"], kind="wallet", label="Unattributed wallet", instrument_id="", party_code="", claim_class="observed_onchain", method="No attribution available", confidence="", verification="not_attributed"),
            dict(address=a["vault"], kind="protocol", label="Tidepool collateral vault", instrument_id="", party_code="PRO1", claim_class="observed_onchain", method="Contract published by the protocol (demo)", confidence=1.0, verification="observed"),
        ]
        for r in adr:
            r |= dict(network="illustrative-ledger", observed_at=obs)
        w(self.raw / "digital_assets" / "addresses.csv", adr, ["network", "address", "kind", "label", "instrument_id", "party_code", "claim_class", "method",
                                                                "confidence", "verification", "observed_at"])

        def rel(typ, sk, si, tk, ti, cls, ver, conf, method, **attrs):
            return dict(rel_type=typ, source_kind=sk, source_ref=si, target_kind=tk, target_ref=ti, claim_class=cls, verification=ver, confidence=conf,
                        method=method, observed_at=obs, detail=";".join(f"{k}={v}" for k, v in attrs.items()))
        rels = [
            rel("token_issuer", "instrument", "DAI-NOTE-1", "party", "TOK1", "verified_legal", "verified", 1.0, "Issuer terms (demo document)"),
            rel("token_underlying", "instrument", "DAI-NOTE-1", "instrument", bond["isin"], "verified_legal", "verified", 1.0, "Terms name the note by security identifier", economic="same claim, counted once"),
            rel("token_issuer", "instrument", "DAI-CREDIT-1", "party", "TOK2", "verified_legal", "verified", 1.0, "Fund prospectus (demo document)"),
            rel("token_issuer", "instrument", "DAI-TREAS-1", "party", "TOK3", "verified_legal", "verified", 1.0, "Fund prospectus (demo document)"),
            rel("token_issuer", "instrument", "DAI-USD-1", "party", "STB1", "verified_legal", "verified", 1.0, "Issuer terms (demo document)"),
            rel("reserve_bank", "party", "STB1", "lender", "B0", "third_party_attribution", "unverified", 0.8, "Issuer transparency report names the bank; no bank confirmation", reserve_share=0.35),
            rel("settlement_asset", "instrument", "DAI-TREAS-1", "instrument", "DAI-USD-1", "verified_legal", "verified", 1.0, "Prospectus: redemptions outside bank hours settle in this stablecoin"),
            rel("holds_token", "address", a["custody"], "instrument", "DAI-CREDIT-1", "observed_onchain", "observed", 1.0, "Ledger balance", balance=600000),
            rel("holds_token", "address", a["custody"], "instrument", "DAI-TREAS-1", "observed_onchain", "observed", 1.0, "Ledger balance", balance=25000),
            rel("holds_token", "address", a["custody"], "instrument", "DAI-USD-1", "observed_onchain", "observed", 1.0, "Ledger balance", balance=6500000),
            rel("holds_token", "address", a["fundx"], "instrument", "DAI-CREDIT-1", "observed_onchain", "observed", 1.0, "Ledger balance", balance=1450000),
            rel("wallet_attribution", "address", a["custody"], "party", "CUS1", "verified_legal", "verified", 1.0, "Custody agreement (demo document)"),
            rel("wallet_attribution", "address", a["fundx"], "lender", "F:KDL3", "third_party_attribution", "unverified", 0.7, "Analytics vendor label; the fund has not confirmed it"),
            rel("collateral_dependency", "address", a["vault"], "instrument", "DAI-CREDIT-1", "observed_onchain", "observed", 1.0, "Token balance locked in the vault", balance=900000),
            rel("collateral_dependency", "party", "PRO1", "instrument", "DAI-USD-1", "observed_onchain", "observed", 1.0, "Vault loans are denominated in this stablecoin"),
            rel("wallet_attribution", "address", a["unknown"], "lender", "F:BSC2", "uncertain", "unverified", 0.35, "Transfer pattern resembles the fund's subscription dates; pattern match only"),
        ]
        w(self.raw / "digital_assets" / "relationships.csv", rels, list(rels[0].keys()))

    def write_all(self) -> None:
        self.identifiers()
        self.fx()
        self.facility_currency()
        self.securities()
        self.contingents()
        self.derivatives()
        self.guarantees()
        self.collateral()
        self.digital_assets()
