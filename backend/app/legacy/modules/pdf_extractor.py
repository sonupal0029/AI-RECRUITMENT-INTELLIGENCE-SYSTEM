import pdfplumber
import PyPDF2
import os
import re

def extract_text_pdfplumber(pdf_path):
    text = ""
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as e:
        print(f"[pdfplumber error] {pdf_path}: {e}")
    return text

def extract_text_pypdf2(pdf_path):
    text = ""
    try:
        with open(pdf_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                extracted = page.extract_text()
                if extracted:
                    text += extracted + "\n"
    except Exception as e:
        print(f"[PyPDF2 error] {pdf_path}: {e}")
    return text

def extract_text_ocr(pdf_path):
    """OCR fallback for scanned/image-based PDFs."""
    text = ""
    try:
        import pytesseract
        from pdf2image import convert_from_path
        pages = convert_from_path(pdf_path, dpi=200)
        for page in pages:
            text += pytesseract.image_to_string(page) + "\n"
        print(f"  [OCR used] {pdf_path}")
    except Exception as e:
        print(f"[OCR error] {pdf_path}: {e}")
    return text

def extract_resume_text(pdf_path):
    """Try pdfplumber → PyPDF2 → OCR fallback."""
    text = extract_text_pdfplumber(pdf_path)
    if not text.strip():
        text = extract_text_pypdf2(pdf_path)
    if not text.strip():
        text = extract_text_ocr(pdf_path)
    return text

def extract_email(text):
    """Extract email address from text."""
    match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', text)
    return match.group(0) if match else None

def extract_phone(text):
    """Extract phone number from text."""
    match = re.search(r'(\+91[-\s]?)?[6-9]\d{9}', text)
    return match.group(0) if match else None

def load_all_resumes(resume_dir):
    """Load all PDFs from the resume directory."""
    resumes = []
    for filename in os.listdir(resume_dir):
        if filename.endswith(".pdf"):
            path = os.path.join(resume_dir, filename)
            text = extract_resume_text(path)
            resumes.append({
                "filename": filename,
                "raw_text": text,
                "email": extract_email(text),
                "phone": extract_phone(text)
            })
            print(f"  [✓] Extracted: {filename}")
    return resumes

# TEST
if __name__ == "__main__":
    from config import RESUME_DIR
    resumes = load_all_resumes(RESUME_DIR)
    print(f"\nTotal resumes loaded: {len(resumes)}")
    if resumes:
        print("\nSample (first 200 chars):")
        print(resumes[0]["raw_text"][:200])
