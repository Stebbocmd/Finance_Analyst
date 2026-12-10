from pypdf import PdfReader as pdf

path = "earnings_logic/NVIDIAAn.pdf"
useful_words = ["gross margin", "outlook", "statements of income", "balance sheets", "cash flows", "free cash flow", "investigation" , "cash and cash equivalents"]

def useful_pages(path: str, useful_words= useful_words) -> str:
    reader = pdf(path)
    block_kept = []

    for num_pag, page in enumerate(reader.pages,start=1):
        text = page.extract_text() or ""
        lower = text.lower()

        if any(word in lower for word in useful_words):
            block_kept.append(f"--- PAGE {num_pag} ---\n{text}")

    return "\n\n".join(block_kept)

if __name__ == "__main__":
    print(useful_pages(path,useful_words))