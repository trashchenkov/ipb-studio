import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
PDF_AVAILABLE=all(importlib.util.find_spec(m) for m in ("reportlab","matplotlib","numpy","PIL","fitz"))


@unittest.skipUnless(PDF_AVAILABLE,"PDF report runtime")
class ThermalReportProvenanceTests(unittest.TestCase):
    def setUp(self):
        import report_local
        import report_shell_network_thermal
        self.report=report_local
        self.renderer=report_shell_network_thermal
        self.request_sha="a"*64
        self.result_sha="b"*64
        self.local=dict(local=True,local_id="local-"+self.request_sha[:16],
                        request_sha256=self.request_sha,result_sha256=self.result_sha,
                        source_commit_sha="c"*40)
        self.publication=dict(local=False,run_id=48201023068,run_attempt=2,
                              source_commit_sha="c"*40,
                              source_run_url="https://github.com/trashchenkov/ipb-studio/actions/runs/48201023068/attempts/2",
                              source_provenance_version=2,created_at="2026-12-09T00:00:00Z",
                              request_sha256=self.request_sha,result_sha256=self.result_sha)

    def document(self,path,meta,*,link=True,link_url=None,show_created=True,extra_link=None):
        """Small actual PDF exercising origin checks; it contains no model results."""
        from xml.sax.saxutils import escape
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate,Paragraph,PageBreak
        import report_pdf as p
        p.fonts();styles=p.styles();story=[]
        ident,run_url=self.renderer.report_identity(meta)
        def text(value):story.append(p.para(value,styles["p"]))
        text("Расчётный отчёт")
        text(("Локальный проверенный результат " if meta["local"] else "Проверенный результат GitHub Actions ")+ident)
        if show_created and meta.get("created_at"):text("Время исходного запуска: "+meta["created_at"])
        text("1. Геометрия")
        text("2. Электрическая постановка")
        text("Проверка происхождения отчёта; нормативная пригодность этим тестом не оценивается.")
        story.append(PageBreak())
        text("3. Электрические потери")
        text("4. Температурное поле")
        text("5. Баланс и согласование")
        text("Продольная шина заземления (G)")
        text("Средний перегрев относительно воздуха")
        text("Прямое решение участка: источник сохранён в JSON.")
        story.append(PageBreak())
        text("6. Заключение")
        text("SHA256 задания "+meta["request_sha256"])
        text("SHA256 результата "+meta["result_sha256"])
        text("Расчётный коммит "+meta["source_commit_sha"])
        if run_url:
            text("Исходный запуск GitHub Actions "+str(meta["run_id"]))
            text("Попытка запуска "+str(meta["run_attempt"]))
            text("URL исходного запуска "+run_url)
        else:
            text("Локальная папка: request.json, manifest.json и payload/final/result.json.")
        if link and (run_url or link_url):
            url=link_url or run_url
            story.append(Paragraph('<link href="'+escape(url,{'"':'&quot;'})+'">Источник</link>',styles["p"]))
        if extra_link:
            story.append(Paragraph('<link href="'+escape(extra_link,{'"':'&quot;'})+'">Артефакты</link>',styles["p"]))
        SimpleDocTemplate(str(path),pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,
                          topMargin=19*mm,bottomMargin=18*mm).build(story)
        return ident

    def check(self,path,meta,*,published):
        ident,_=self.renderer.report_identity(meta)
        return self.report.check_pdf(path,self.request_sha,self.result_sha,ident,
                                     "femm_return_network_thermal",
                                     publication=meta if published else None)

    def test_local_and_publication_identities_are_separate(self):
        self.assertEqual(self.renderer.report_identity(self.local),(self.local["local_id"],None))
        self.assertEqual(self.renderer.report_identity(self.publication),
                         ("run-48201023068/attempt-2",self.publication["source_run_url"]))
        for change in ({"local":True},{"local_id":self.local["local_id"]},
                       {"local":"false"},{"run_id":True},{"run_id":0},
                       {"run_attempt":True},{"run_attempt":0},{"run_attempt":"2"},
                       {"source_commit_sha":"unknown"},
                       {"source_run_url":"https://github.com/trashchenkov/ipb-studio/actions/runs/1"},
                       {"source_run_url":self.publication["source_run_url"]+"?attempt=2"},
                       {"source_run_url":self.publication["source_run_url"].replace("/attempts/2","/attempts/3")},
                       {"source_run_url":"https://example.com/actions/runs/48201023068"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.renderer.report_identity({**self.publication,**change})

    def test_actual_published_pdf_requires_exact_run_attempt_commit_and_link(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"published.pdf"
            self.document(path,self.publication)
            self.assertEqual(self.check(path,self.publication,published=True),3)
            for change in ({"run_attempt":3},{"source_commit_sha":"d"*40},
                           {"request_sha256":"e"*64},
                           {"run_id":48201023069,"source_run_url":self.publication["source_run_url"][:-1]+"9"}):
                with self.subTest(change=change),self.assertRaises((AssertionError,ValueError)):
                    self.check(path,{**self.publication,**change},published=True)
            with self.assertRaises(AssertionError):
                self.check(path,self.publication,published=False)

    def test_visible_url_without_correct_clickable_link_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for name,options in (("missing",dict(link=False)),
                                 ("wrong",dict(link_url=self.publication["source_run_url"][:-1]+"9")),
                                 ("base",dict(link_url=self.publication["source_run_url"].split("/attempts/")[0])),
                                 ("mixed",dict(extra_link=self.publication["source_run_url"].split("/attempts/")[0]))):
                path=Path(d)/(name+".pdf")
                self.document(path,self.publication,**options)
                with self.subTest(name=name),self.assertRaises(AssertionError):
                    self.check(path,self.publication,published=True)

    def test_complete_origin_requires_source_timestamp_and_exact_url(self):
        for change in ({"source_run_url":self.publication["source_run_url"].split("/attempts/")[0]},
                       {"created_at":None},{"created_at":"2026-12-09"},
                       {"source_provenance_version":True},{"source_provenance_version":3}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.renderer.report_identity({**self.publication,**change})
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"timestamp.pdf"
            self.document(path,self.publication,show_created=False)
            with self.assertRaisesRegex(AssertionError,"source creation timestamp"):
                self.check(path,self.publication,published=True)
            self.document(path,self.publication)
            with self.assertRaisesRegex(AssertionError,"source creation timestamp"):
                self.check(path,{**self.publication,"created_at":"2026-12-08T23:59:59Z"},published=True)

    def test_legacy_base_url_remains_valid_but_new_rendering_uses_exact_attempt(self):
        legacy={key:value for key,value in self.publication.items()
                if key not in ("source_provenance_version","created_at")}
        legacy["source_run_url"]=legacy["source_run_url"].split("/attempts/")[0]
        self.assertEqual(self.renderer.report_identity(legacy)[1],legacy["source_run_url"])
        self.assertEqual(self.renderer.report_identity(legacy,rendering=True)[1],self.publication["source_run_url"])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"legacy.pdf"
            self.document(path,legacy)
            before=path.read_bytes()
            self.assertEqual(self.check(path,legacy,published=True),3)
            self.assertEqual(path.read_bytes(),before)
            with self.assertRaises(AssertionError):self.check(path,self.publication,published=True)

    def test_committed_attempt_qualified_pdf_predates_precise_origin_contract(self):
        base=ROOT/"studies/shell-network-thermal"
        entry=next(e for e in json.loads((base/"index.json").read_text())["entries"]
                   if e["id"]=="run-48257782604/attempt-1/user")
        self.assertNotIn("source_provenance_version",entry)
        meta=dict(local=False,run_id=entry["run_id"],run_attempt=entry["run_attempt"],
                  source_commit_sha=entry["source_commit_sha"],
                  source_run_url=f"https://github.com/trashchenkov/ipb-studio/actions/runs/{entry['run_id']}",
                  request_sha256=entry["files_sha256"]["request.json"],
                  result_sha256=entry["files_sha256"]["result.json"])
        pdf=base/entry["id"]/"report.pdf";before=pdf.read_bytes()
        ident,_=self.renderer.report_identity(meta)
        self.assertGreaterEqual(self.report.check_pdf(pdf,meta["request_sha256"],meta["result_sha256"],
                                ident,entry["kind"],publication=meta),3)
        self.assertEqual(pdf.read_bytes(),before)
        exact={**meta,"source_provenance_version":2,"created_at":entry["created_at"],
               "source_run_url":meta["source_run_url"]+f"/attempts/{entry['run_attempt']}"}
        with self.assertRaises(AssertionError):
            self.report.check_pdf(pdf,meta["request_sha256"],meta["result_sha256"],ident,entry["kind"],publication=exact)

    def test_local_pdf_still_forbids_cloud_provenance(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"local.pdf"
            self.document(path,self.local)
            self.assertEqual(self.check(path,self.local,published=False),3)
            with self.assertRaises(AssertionError):
                self.check(path,self.publication,published=True)
            path=Path(d)/"local-with-cloud-link.pdf"
            self.document(path,self.local,link_url=self.publication["source_run_url"])
            with self.assertRaises(AssertionError):
                self.check(path,self.local,published=False)
