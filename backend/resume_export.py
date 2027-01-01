"""Generate project-focused resume files without storing personal resume data."""
import io
import re
import textwrap
import zipfile
from xml.etree import ElementTree

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.style import WD_STYLE_TYPE
from docx.shared import Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, KeepTogether

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
ElementTree.register_namespace("w", _W_NS)
ElementTree.register_namespace("", _CT_NS)


def _resume_lines(resume: dict) -> list[tuple[str, bool]]:
    lines = []
    name = resume.get("name", "").strip()
    if name:
        lines.append((name, True))
    contact = " | ".join(
        value.strip()
        for value in (resume.get("email", ""), resume.get("phone", ""), resume.get("linkedin", ""))
        if value and value.strip()
    )
    if contact:
        lines.append((contact, False))
    for section, label in (("summary", "Summary"), ("education", "Education"), ("experience", "Experience")):
        content = resume.get(section, "").strip()
        if content:
            lines.extend([(label, True), (content, False)])
    skills = resume.get("skills", [])
    if skills:
        lines.extend([("Technical skills", True), (", ".join(skills), False)])
    projects = resume.get("projects", [])
    if projects:
        lines.append(("Selected projects", True))
        for project in projects:
            lines.append((project.get("title", "Project"), True))
            description = project.get("description", "").strip()
            if description:
                lines.append((description, False))
            github_url = project.get("github_url", "").strip()
            if github_url:
                lines.append((github_url, False))
            for bullet in project.get("bullets", []):
                text = bullet.get("text", "").strip() if isinstance(bullet, dict) else str(bullet).strip()
                if text:
                    lines.append((f"- {text}", False))
    if not lines:
        raise ValueError("Add resume details or at least one selected project before exporting.")
    return lines


def build_pdf(resume: dict) -> bytes:
    lines = _resume_lines(resume)
    if not lines:
        raise ValueError("Resume content is empty.")

    output = io.BytesIO()
    template = resume.get("template", "Modern ATS Resume")
    accent = colors.HexColor("#0f766e") if "AI/ML" not in template else colors.HexColor("#6d28d9")
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=13 * mm,
        bottomMargin=13 * mm,
        title=resume.get("name") or "Professional Resume",
        author=resume.get("name") or "",
    )
    styles = getSampleStyleSheet()
    name_style = ParagraphStyle(
        "ResumeName", parent=styles["Title"],
        fontName="Helvetica-Bold", fontSize=19, leading=22,
        textColor=colors.HexColor("#17272d"), alignment=1, spaceAfter=3,
    )
    contact_style = ParagraphStyle(
        "ResumeContact", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9, leading=12,
        textColor=colors.HexColor("#475569"), alignment=1, spaceAfter=8,
    )
    heading_style = ParagraphStyle(
        "ResumeHeading", parent=styles["Heading2"],
        fontName="Helvetica-Bold", fontSize=11, leading=14,
        textColor=accent, spaceBefore=7, spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "ResumeBody", parent=styles["Normal"],
        fontName="Helvetica", fontSize=9.5, leading=13,
        textColor=colors.HexColor("#1f2937"), spaceAfter=3,
    )
    story = []
    name = resume.get("name", "").strip()
    if name:
        story.append(Paragraph(name, name_style))
    contact = " | ".join(
        value.strip()
        for value in (
            resume.get("email", ""), resume.get("phone", ""),
            resume.get("location", ""), resume.get("linkedin", ""),
            resume.get("github", ""), resume.get("portfolio", ""),
        )
        if value and value.strip()
    )
    if contact:
        story.append(Paragraph(contact, contact_style))
    section_labels = {
        "Career objective": resume.get("objective", "").strip(),
        "Summary": resume.get("summary", "").strip(),
        "Education": resume.get("education", "").strip(),
        "Technical skills": ", ".join(resume.get("skills", [])) if resume.get("skills") else "",
        "Experience": resume.get("experience", "").strip(),
        "Internships": resume.get("internships", "").strip(),
        "Certifications": resume.get("certifications", "").strip(),
        "Achievements": resume.get("achievements", "").strip(),
        "Selected projects": "",
    }
    for label, content in section_labels.items():
        if content:
            story.append(Paragraph(label, heading_style))
            story.append(Paragraph(content.replace("\n", "<br/>"), body_style))
    projects = resume.get("projects", [])
    if projects:
        story.append(Paragraph("Selected projects", heading_style))
        for project in projects:
            title = project.get("title", "Project").strip()
            description = project.get("description", "").strip()
            url = project.get("github_url", "").strip()
            project_block = []
            if title:
                project_block.append(Paragraph(f"<b>{title}</b>", body_style))
            if description:
                project_block.append(Paragraph(description, body_style))
            if url:
                project_block.append(Paragraph(f'<link href="{url}" color="#0f766e">{url}</link>', body_style))
            for bullet in project.get("bullets", []):
                text = bullet.get("text", "").strip() if isinstance(bullet, dict) else str(bullet).strip()
                if text:
                    project_block.append(Paragraph(f"• {text}", body_style))
            if project_block:
                story.append(KeepTogether(project_block))
    doc.build(story)
    result = output.getvalue()
    if not result:
        raise RuntimeError("PDF generation returned no bytes.")
    return result


def _word_paragraph(text: str, bold: bool = False):
    paragraph = ElementTree.Element(f"{{{_W_NS}}}p")
    run = ElementTree.SubElement(paragraph, f"{{{_W_NS}}}r")
    if bold:
        properties = ElementTree.SubElement(run, f"{{{_W_NS}}}rPr")
        ElementTree.SubElement(properties, f"{{{_W_NS}}}b")
    text_node = ElementTree.SubElement(run, f"{{{_W_NS}}}t")
    text_node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    text_node.text = text
    return paragraph


def build_docx(resume: dict) -> bytes:
    if not _resume_lines(resume):
        raise ValueError("Resume content is empty.")
    from docx.shared import RGBColor

    document = Document()
    section = document.sections[0]
    section.top_margin = Inches(0.55)
    section.bottom_margin = Inches(0.55)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)

    name = resume.get("name", "").strip()
    if name:
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = paragraph.add_run(name)
        run.bold = True
        run.font.size = Pt(18)

    contact = " | ".join(
        value.strip()
        for value in (
            resume.get("email", ""), resume.get("phone", ""), resume.get("location", ""),
            resume.get("linkedin", ""), resume.get("github", ""), resume.get("portfolio", ""),
        )
        if value and value.strip()
    )
    if contact:
        paragraph = document.add_paragraph(contact)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def add_heading(text: str) -> None:
        document.add_heading(text, level=2)

    skills = resume.get("skills", [])
    if skills:
        add_heading("Technical skills")
        document.add_paragraph(", ".join(skills))
    sections = (
        ("Career objective", resume.get("objective", "")),
        ("Summary", resume.get("summary", "")),
        ("Education", resume.get("education", "")),
        ("Experience", resume.get("experience", "")),
        ("Internships", resume.get("internships", "")),
        ("Certifications", resume.get("certifications", "")),
        ("Achievements", resume.get("achievements", "")),
    )
    for label, content in sections:
        if content and content.strip():
            add_heading(label)
            for line in content.strip().splitlines():
                document.add_paragraph(line.strip())
    projects = resume.get("projects", [])
    if projects:
        add_heading("Selected projects")
        for project in projects:
            title = project.get("title", "").strip()
            if title:
                paragraph = document.add_paragraph()
                run = paragraph.add_run(title)
                run.bold = True
            description = project.get("description", "").strip()
            if description:
                document.add_paragraph(description)
            url = project.get("github_url", "").strip()
            if url:
                paragraph = document.add_paragraph()
                run = paragraph.add_run(url)
                run.font.underline = True
                run.font.color.rgb = RGBColor(15, 118, 110)
            for bullet in project.get("bullets", []):
                text = bullet.get("text", "").strip() if isinstance(bullet, dict) else str(bullet).strip()
                if text:
                    document.add_paragraph(text, style="List Bullet")
    output = io.BytesIO()
    document.save(output)
    result = output.getvalue()
    if not result:
        raise RuntimeError("DOCX generation returned no bytes.")
    return result


def sanitize_filename(name: str) -> str:
    filename = re.sub(r"[^A-Za-z0-9_-]+", "-", name.strip()).strip("-")
    return (filename or "resume")[:60]
