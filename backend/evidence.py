"""Checks generated claims against the text of the paper."""
import re
import unicodedata

NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
CONTEXT = 130


def letters(text):
    """Letters and digits only, so line breaks and hyphenation in PDFs do not matter."""
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char).casefold():
            if c.isalnum():
                yield c, i


def tidy(text):
    """Undo line breaks. Keep the hyphen in compounds such as English-to-German."""
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=[a-z]+-)", "-", text)
    return " ".join(re.sub(r"(?<=\w)-\s*\n\s*(?=[a-z])", "", text).split())


class Evidence:
    def __init__(self, blocks):
        self.blocks = blocks
        found = [(c, b, i) for b, block in enumerate(blocks) for c, i in letters(block["text"])]
        self.key = "".join(c for c, _, _ in found)
        self.where = [(b, i) for _, b, i in found]
        self.numbers = {float(n.replace(",", "")) for block in blocks
                        for n in NUMBER.findall(block["text"])}

    def locate(self, quote):
        """Find a quote in the paper. Returns its page and surrounding text, or None."""
        key = "".join(c for c, _ in letters(quote))
        at = self.key.find(key) if len(key) >= 20 else -1
        if at < 0:
            return None
        block, start = self.where[at]
        last, end = self.where[at + len(key) - 1]
        text = self.blocks[block]["text"]
        if last != block:  # The quote runs on to the next page.
            end = len(text) - 1
        end += 1
        while end < len(text) and text[end] in ".!?)]%\"'”’":
            end += 1
        # Leave out the title block with author names and emails.
        before = tidy(re.split(r"\b(?:Abstract|ABSTRACT)\b", text[:start])[-1])
        after = tidy(text[end:])
        if len(before) > CONTEXT:
            before = "… " + before[-CONTEXT:].split(" ", 1)[-1]
        if len(after) > CONTEXT:
            after = after[:CONTEXT].rsplit(" ", 1)[0] + " …"
        return dict(page=self.blocks[block].get("page"), before=before,
                    quote=tidy(text[start:end]), after=after)

    def unknown(self, text):
        """Numbers in the text that the paper does not contain. Single digits are left out: people count with them."""
        found = dict.fromkeys(n for n in NUMBER.findall(text) if len(n) > 1)
        return [n for n in found if float(n.replace(",", "")) not in self.numbers]

    def supports(self, values):
        return all(v in self.numbers for v in values)
