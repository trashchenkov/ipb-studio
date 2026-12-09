import importlib.util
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
                              source_run_url="https://github.com/trashchenkov/ipb-studio/actions/runs/48201023068",
                              request_sha256=self.request_sha,result_sha256=self.result_sha)

    def document(self,path,meta,*,link=True,link_url=None):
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
                with self.subTest(change=change),self.assertRaises(AssertionError):
                    self.check(path,{**self.publication,**change},published=True)
            with self.assertRaises(AssertionError):
                self.check(path,self.publication,published=False)

    def test_visible_url_without_correct_clickable_link_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            for name,options in (("missing",dict(link=False)),
                                 ("wrong",dict(link_url=self.publication["source_run_url"][:-1]+"9"))):
                path=Path(d)/(name+".pdf")
                self.document(path,self.publication,**options)
                with self.subTest(name=name),self.assertRaises(AssertionError):
                    self.check(path,self.publication,published=True)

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
