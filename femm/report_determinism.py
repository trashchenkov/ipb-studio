"""Stable ReportLab output without claiming an unknown generation time.

The renderers supply the saved source provenance in the document itself.
ReportLab's invariant mode fixes font subsets and other internal identifiers,
but normally also writes a synthetic CreationDate/ModDate.  Omit those dates
and seed the file ID without either the wall clock or SOURCE_DATE_EPOCH.
The ReportLab version, fonts and image stack remain part of the pinned build
environment; this is not a promise of identical PDFs across library versions.
"""
from hashlib import md5

from reportlab.pdfbase.pdfdoc import PDFDictionary, PDFInfo, PDFName, PDFString
from reportlab.pdfgen.canvas import Canvas


class UndatedPDFInfo(PDFInfo):
    """Keep ordinary document metadata, without inventing creation dates."""

    def format(self, document):
        values = {
            key: PDFString(getattr(self, key.lower()))
            for key in ("Title", "Author", "Subject", "Keywords", "Creator", "Producer")
        }
        values["Trapped"] = PDFName(self.trapped)
        return PDFDictionary(values).format(document)


class DeterministicCanvas(Canvas):
    """Canvas factory for ``SimpleDocTemplate.build(canvasmaker=...)``."""

    def __init__(self, *args, **kwargs):
        kwargs["invariant"] = True
        super().__init__(*args, **kwargs)
        info = UndatedPDFInfo()
        info.__dict__.update(self._doc.info.__dict__)
        self._doc.info = info
        # ReportLab normally seeds this hash with a timestamp, even when that
        # timestamp comes from SOURCE_DATE_EPOCH.  Its normal metadata digest
        # still contributes to the ID when the document is finalized.
        self._doc.signature = md5(b"IPB Studio deterministic PDF v1", usedforsecurity=False)
