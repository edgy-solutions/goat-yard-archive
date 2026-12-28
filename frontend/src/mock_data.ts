
// Mock Data for testing the UI without backend
export const MOCK_CITATION = {
  text: "And Jesus, when he was baptized, went up straightway out of the water: and, lo, the heavens were opened unto him, and he saw the Spirit of God descending like a dove, and lighting upon him: And lo a voice from heaven, saying, This is my beloved Son, in whom I am well pleased.",
  // 287 is the scan FILE page, which is what page_id and image_url address.
  // The citation must carry the PRINTED page: volume 1's offset is 88, so
  // file 287 is printed page 199 (D-009). The old fixture taught the next
  // reader that the citation shows the file page, which is the defect.
  page_id: "VOL1_P287",
  image_url: "/scans/vol1/p287.jpg", // Placeholder
  citation: "[Vol 1, p. 199]",
  scan_json: { "x": 428, "y": 672, "w": 885, "h": 499 }, // The Highlight
  original_dims: { "w": 2500, "h": 3800 } // Resolution of OCR source
};
