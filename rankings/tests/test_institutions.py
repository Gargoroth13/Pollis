"""Rankings de empresas (14.3.2, 14.3.3, 14.3.6, 14.4.2) e de escolas (14.3.8): usam só dados dos sistemas donos, sem pontuação própria."""
from companies import jobs, stock
from companies.constants import StockOperation
from companies.models import Company
from companies.tests.test_production import ProductionBase
from catalog import services as catalog
from ledger.money import competence_day_of
from market.rollup import day_bounds
from schools.models import QualityDay
from schools.tests.base import SchoolBase
from rankings import institutions, live, records
from rankings.constants import Cat


class CompanyRankingTests(ProductionBase):
    hiring_on_credit = True

    def rows(self, cat):
        return [(r["entity_id"], r["value"], r["rank"]) for r in live.live_ranking(cat, at=self.clk.now())["entries"]]

    def test_stars_come_first_and_employees_break_the_tie(self):
        third_firm = self.found(self.third, "retail", "Terceira", 0)
        self.assertEqual(self.rows(Cat.BIGGEST_COMPANY), [(self.firm, [1, 1], 1), (self.company, [1, 0], 2), (third_firm, [1, 0], 2)])
        self.set_stars(2, third_firm)
        self.assertEqual(self.rows(Cat.BIGGEST_COMPANY)[0], (third_firm, [2, 0], 1))
        Company.objects.filter(pk=third_firm).update(status="archived")
        self.assertNotIn(third_firm, [r[0] for r in self.rows(Cat.BIGGEST_COMPANY)])
        self.assertEqual(live.live_ranking(Cat.BIGGEST_COMPANY)["entries"][0]["display"], "1★, 1 funcionários")

    def test_the_employer_is_the_owner_with_the_staff_of_all_companies(self):
        p4 = self.new_player("p4")
        self.hire(p4, company=self.company)
        self.assertEqual(self.rows(Cat.BIGGEST_EMPLOYER), [(self.boss.pk, 2, 1)])
        jobs.resign(p4.pk)
        jobs.resign(self.worker.pk)
        self.assertEqual(self.rows(Cat.BIGGEST_EMPLOYER), [])                                  # só vínculos atuais; nenhum valor inventado

    def test_production_is_what_was_made_at_catalog_price_inside_fourteen_closed_days(self):
        company = Company.objects.get(pk=self.firm)

        def make(product, units, day_offset, key):
            at = day_bounds(competence_day_of(self.clk.now()) + day_offset)[0] + 60
            moved = stock.apply_locked(company, catalog.get_product(product), units, StockOperation.PRODUCTION, origin="t", destination="t", key=key,
                                       reference_kind="t", reference_id=key, at=at)
            self.assertTrue(moved.ok, moved)
        self.audit_companies_at_end = False                                                     # produção escrita direto no estoque, sem Trabalho
        make("flour", 3, -1, "a")
        make("cheese", 2, -14, "b")
        make("flour", 20, -15, "old")
        make("flour", 20, 0, "today")
        price = {k: int(catalog.get_product(k).base_price * 100) for k in ("flour", "cheese")}
        entry = live.live_ranking(Cat.PRODUCTION, at=self.clk.now())["entries"][0]
        self.assertEqual((entry["entity_id"], entry["value"]), (self.firm, 3 * price["flour"] + 2 * price["cheese"]))
        self.assertEqual(entry["detail"]["units"], {"cheese": 2, "flour": 3})

    def test_the_company_record_keeps_the_peak_after_the_staff_leaves(self):
        p4, p5 = self.new_player("p4"), self.new_player("p5")
        self.hire(p4, company=self.firm)
        peak_at = self.clk.now()
        self.assertEqual(institutions.employee_peak(self.firm), {"employees": 2, "at": peak_at})
        institutions.sweep_company_record(self.clk.now())
        for p in (p4, self.worker):
            jobs.resign(p.pk)
        self.clk.advance(days=1)
        self.hire(p5, company=self.company)
        institutions.sweep_company_record(self.clk.now())
        rec = records.current(Cat.COMPANY_RECORD)
        self.assertEqual((rec.entity_id, rec.value, rec.metadata["peak_employees"], rec.recorded_at), (self.firm, 1, 2, peak_at))
        self.set_stars(2, self.company)
        institutions.sweep_company_record(self.clk.now())
        self.assertEqual(records.current(Cat.COMPANY_RECORD).entity_id, self.company)           # estrela vale mais que pico


class SchoolRankingTests(SchoolBase):
    def test_the_best_school_is_the_one_with_the_highest_quality_today(self):
        institutions.register_namers()
        other = self.make_school(name="Colégio B", neighborhood=self.other_neighborhood())
        day = competence_day_of(self.clk.now())
        self.audit_schools_at_end = False                                                       # a qualidade é escrita direto (o cálculo é das Escolas)
        QualityDay.objects.filter(school=other, day=day).update(quality=12)
        rows = live.live_ranking(Cat.BEST_SCHOOL, at=self.clk.now())["entries"]
        self.assertEqual((rows[0]["entity_id"], rows[0]["name"], rows[0]["value"]), (other.pk, "Colégio B", 12))
        self.assertEqual(live.live_ranking(Cat.BEST_SCHOOL, at=self.clk.now() + 5 * 86_400)["entries"], [])      # sem qualidade do dia: sem dados
