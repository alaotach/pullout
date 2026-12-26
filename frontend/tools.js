(() => {
  "use strict";

  const CATEGORIES = [
    { id: "all", label: "All" },
    { id: "video", label: "Video" },
    { id: "pdf-organize", label: "Organize PDF" },
    { id: "pdf-optimize", label: "Optimize PDF" },
    { id: "pdf-convert", label: "Convert PDF" },
    { id: "pdf-edit", label: "Edit & Security PDF" },
    { id: "image", label: "Image Tools" },
    { id: "utility", label: "Utilities" },
  ];

  // Uniform 20x20 minimal stroke icons (no emojis, no complex SVG illustrations)
  const ICONS = {
    video: `<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/>`,
    merge: `<rect x="3" y="4" width="8" height="16" rx="1.5"/><rect x="13" y="4" width="8" height="16" rx="1.5"/>`,
    split: `<path d="M12 3v18"/><path d="m8 8-4 4 4 4"/><path d="m16 8 4 4-4 4"/>`,
    compress: `<path d="M4 14h6v6"/><path d="M20 10h-6V4"/><path d="m14 10 7-7"/><path d="m3 21 7-7"/>`,
    doc: `<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8"/><path d="M8 17h5"/>`,
    image: `<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>`,
    resize: `<path d="M15 3h6v6"/><path d="M9 21H3v-6"/><path d="m21 3-7 7"/><path d="m3 21 7-7"/>`,
    target: `<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>`,
    crop: `<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/>`,
    rotate: `<path d="M21 12a9 9 0 1 1-9-9c2.5 0 4.9 1 6.7 2.7L21 8"/><path d="M21 3v5h-5"/>`,
    sliders: `<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M2 14h4"/><path d="M10 8h4"/><path d="M18 16h4"/>`,
    shield: `<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>`,
    lock: `<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>`,
    unlock: `<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/>`,
    edit: `<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>`,
    hash: `<path d="M4 9h16"/><path d="M4 15h16"/><path d="M10 3 8 21"/><path d="M16 3l-2 18"/>`,
    qr: `<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3h-3z"/><path d="M18 18h3v3h-3z"/>`,
    rename: `<path d="M4 7V4h16v3"/><path d="M9 20h6"/><path d="M12 4v16"/>`,
  };

  const TOOLS = [
    // Video
    {
      id: "video-downloader",
      category: "video",
      title: "Universal Video Downloader",
      desc: "Download video or audio from YouTube, Shorts, Reels, TikTok, Dailymotion, Vimeo, Reddit, X, and 1,800+ supported sites with ffmpeg audio merge.",
      icon: "video",
      accent: "#10b981",
      action: () => {
        document.getElementById("downloader").scrollIntoView({ behavior: "smooth" });
        document.getElementById("url-input")?.focus();
      },
    },
    // Image Tools
    {
      id: "img-target-size",
      category: "image",
      title: "Resize Image to Fixed Size",
      desc: "Compress and resize any photo to hit an exact target file size like 20 KB, 50 KB, 100 KB, or 2 MB for portals and forms.",
      icon: "target",
      accent: "#f59e0b",
      endpoint: "/api/image/target-size",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "target_kb", label: "Target max size (KB)", type: "number", value: 100, min: 5, max: 20000 },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["webp", "WebP"]], value: "jpg" },
        { name: "max_width", label: "Max width px (optional)", type: "number", value: 0, min: 0, max: 8000 },
        { name: "max_height", label: "Max height px (optional)", type: "number", value: 0, min: 0, max: 8000 },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "passport_photo" },
      ],
    },
    {
      id: "img-resize",
      category: "image",
      title: "Resize Image",
      desc: "Resize JPG, PNG, or WebP images by exact pixel width and height or by percentage scale while keeping crisp quality.",
      icon: "resize",
      accent: "#38bdf8",
      endpoint: "/api/image/resize",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "width", label: "Width (px, 0 = auto)", type: "number", value: 1280, min: 0, max: 8000 },
        { name: "height", label: "Height (px, 0 = auto)", type: "number", value: 0, min: 0, max: 8000 },
        { name: "percent", label: "Scale % (overrides px)", type: "number", value: 0, min: 0, max: 500 },
        { name: "keep_aspect", label: "Keep aspect ratio", type: "checkbox", value: true },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "jpg" },
        { name: "quality", label: "Quality (10-100)", type: "range", value: 90, min: 10, max: 100 },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "resized" },
      ],
    },
    {
      id: "img-compress",
      category: "image",
      title: "Compress Image",
      desc: "Reduce image file size with smart lossy optimization while preserving visual clarity across JPG, WebP, and PNG.",
      icon: "compress",
      accent: "#10b981",
      endpoint: "/api/image/compress",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "quality", label: "Quality (10-95)", type: "range", value: 72, min: 10, max: 95 },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["webp", "WebP"], ["png", "PNG"]], value: "jpg" },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "compressed" },
      ],
    },
    {
      id: "img-convert",
      category: "image",
      title: "Convert Image Format",
      desc: "Convert images cleanly between JPG, PNG, WebP, BMP, GIF, TIFF, and ICO.",
      icon: "image",
      accent: "#06b6d4",
      endpoint: "/api/image/convert",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "output_format", label: "Target format", type: "select", options: [["webp", "WebP"], ["jpg", "JPG"], ["png", "PNG"], ["bmp", "BMP"], ["gif", "GIF"], ["tiff", "TIFF"], ["ico", "ICO (256px)"]], value: "webp" },
        { name: "quality", label: "Quality (10-100)", type: "range", value: 90, min: 10, max: 100 },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "converted" },
      ],
    },
    {
      id: "img-edit",
      category: "image",
      title: "Edit Image",
      desc: "Adjust brightness, contrast, saturation, sharpness, Gaussian blur, grayscale, or invert colors.",
      icon: "sliders",
      accent: "#f97316",
      endpoint: "/api/image/edit",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "brightness", label: "Brightness (0.2 - 2.5)", type: "number", value: 1.0, step: 0.1, min: 0.2, max: 2.5 },
        { name: "contrast", label: "Contrast (0.2 - 2.5)", type: "number", value: 1.0, step: 0.1, min: 0.2, max: 2.5 },
        { name: "saturation", label: "Saturation (0 - 2.5)", type: "number", value: 1.0, step: 0.1, min: 0, max: 2.5 },
        { name: "sharpness", label: "Sharpness (0 - 3.0)", type: "number", value: 1.0, step: 0.1, min: 0, max: 3.0 },
        { name: "blur", label: "Blur radius (0 - 20)", type: "number", value: 0, step: 0.5, min: 0, max: 20 },
        { name: "grayscale", label: "Grayscale (Black & White)", type: "checkbox", value: false },
        { name: "invert", label: "Invert colors", type: "checkbox", value: false },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "jpg" },
      ],
    },
    {
      id: "img-crop",
      category: "image",
      title: "Crop Image",
      desc: "Crop images to 1:1, 4:3, 16:9, 9:16, Passport (35×45), or custom percentage boundaries.",
      icon: "crop",
      accent: "#14b8a6",
      endpoint: "/api/image/crop",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "aspect", label: "Aspect preset", type: "select", options: [["1:1", "Square (1:1)"], ["passport", "Passport (35:45)"], ["16:9", "Landscape (16:9)"], ["9:16", "Portrait / Reel (9:16)"], ["4:3", "Classic (4:3)"], ["3:2", "Photo (3:2)"], ["free", "Custom % below"]], value: "1:1" },
        { name: "x_pct", label: "Start X (%)", type: "number", value: 0, min: 0, max: 99 },
        { name: "y_pct", label: "Start Y (%)", type: "number", value: 0, min: 0, max: 99 },
        { name: "w_pct", label: "Width (%)", type: "number", value: 100, min: 1, max: 100 },
        { name: "h_pct", label: "Height (%)", type: "number", value: 100, min: 1, max: 100 },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "jpg" },
      ],
    },
    {
      id: "img-rotate",
      category: "image",
      title: "Rotate & Flip Image",
      desc: "Rotate images by 90°, 180°, 270°, or any custom angle and flip horizontally or vertically.",
      icon: "rotate",
      accent: "#38bdf8",
      endpoint: "/api/image/rotate",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "angle", label: "Rotate clockwise (deg)", type: "number", value: 90, min: -360, max: 360 },
        { name: "flip_h", label: "Flip horizontally (mirror)", type: "checkbox", value: false },
        { name: "flip_v", label: "Flip vertically", type: "checkbox", value: false },
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "jpg" },
      ],
    },
    {
      id: "img-watermark",
      category: "image",
      title: "Watermark Image",
      desc: "Stamp custom text watermarks across photos with configurable opacity, size, color, and tile pattern.",
      icon: "edit",
      accent: "#f59e0b",
      endpoint: "/api/image/watermark",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "text", label: "Watermark text", type: "text", value: "PULLOUT", required: true },
        { name: "position", label: "Position", type: "select", options: [["bottom-right", "Bottom right"], ["bottom-left", "Bottom left"], ["top-right", "Top right"], ["top-left", "Top left"], ["center", "Center"], ["tile", "Tiled pattern"]], value: "bottom-right" },
        { name: "opacity", label: "Opacity % (5-100)", type: "range", value: 50, min: 5, max: 100 },
        { name: "font_size", label: "Font size (px)", type: "number", value: 42, min: 12, max: 240 },
        { name: "color", label: "Color", type: "color", value: "#ffffff" },
      ],
    },
    {
      id: "img-strip-exif",
      category: "image",
      title: "Strip Image Metadata",
      desc: "Remove hidden EXIF, GPS location, camera model, and software tags for privacy before sharing.",
      icon: "shield",
      accent: "#ef4444",
      endpoint: "/api/image/strip-metadata",
      fileField: "file",
      accept: "image/*",
      multiple: false,
      fields: [
        { name: "output_format", label: "Output format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "jpg" },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "clean_photo" },
      ],
    },
    {
      id: "img-rename",
      category: "image",
      title: "Rename Images (Batch)",
      desc: "Rename one or multiple images with prefix, suffix, sequential numbering, and optional format conversion as a ZIP.",
      icon: "rename",
      accent: "#22c55e",
      endpoint: "/api/image/rename",
      fileField: "files",
      accept: "image/*",
      multiple: true,
      fields: [
        { name: "prefix", label: "Filename prefix", type: "text", value: "photo" },
        { name: "suffix", label: "Filename suffix (optional)", type: "text", placeholder: "2026" },
        { name: "start_index", label: "Start numbering at", type: "number", value: 1, min: 0, max: 9999 },
        { name: "output_format", label: "Convert format", type: "select", options: [["keep", "Keep original"], ["jpg", "JPG"], ["png", "PNG"], ["webp", "WebP"]], value: "keep" },
      ],
    },
    // PDF Tools
    {
      id: "pdf-merge",
      category: "pdf-organize",
      title: "Merge PDF",
      desc: "Combine multiple PDF documents in exact order into a single clean PDF file.",
      icon: "merge",
      accent: "#ef4444",
      endpoint: "/api/pdf/merge",
      fileField: "files",
      accept: "application/pdf,.pdf",
      multiple: true,
      fields: [
        { name: "output_name", label: "Output filename", type: "text", value: "merged_document" },
      ],
    },
    {
      id: "pdf-split",
      category: "pdf-organize",
      title: "Split PDF",
      desc: "Extract specific page ranges (e.g., 1-3, 5) or burst every page into separate PDF files in a ZIP.",
      icon: "split",
      accent: "#f97316",
      endpoint: "/api/pdf/split",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "mode", label: "Split mode", type: "select", options: [["range", "Extract page range"], ["burst", "Every page as separate PDF (ZIP)"]], value: "range" },
        { name: "pages", label: "Pages (e.g. 1-3, 5)", type: "text", value: "1-2" },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "split_doc" },
      ],
    },
    {
      id: "pdf-organize",
      category: "pdf-organize",
      title: "Organize PDF",
      desc: "Reorder or remove pages by entering the exact page sequence you want to keep (e.g., 3,1,2,5).",
      icon: "doc",
      accent: "#ef4444",
      endpoint: "/api/pdf/organize",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "order", label: "New page order (e.g. 1,3,2,4-6)", type: "text", value: "1", required: true },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "reordered" },
      ],
    },
    {
      id: "pdf-compress",
      category: "pdf-optimize",
      title: "Compress PDF",
      desc: "Shrink PDF file size using stream deflation and smart embedded image compression.",
      icon: "compress",
      accent: "#10b981",
      endpoint: "/api/pdf/compress",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "level", label: "Compression level", type: "select", options: [["low", "Low (lossless cleanup)"], ["medium", "Medium (balanced)"], ["high", "High (smallest size)"]], value: "medium" },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "compressed" },
      ],
    },
    {
      id: "pdf-to-images",
      category: "pdf-convert",
      title: "PDF to JPG / PNG",
      desc: "Render every PDF page into crisp high-DPI JPG or PNG images (returns single file or ZIP).",
      icon: "image",
      accent: "#eab308",
      endpoint: "/api/pdf/to-images",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "image_format", label: "Image format", type: "select", options: [["jpg", "JPG"], ["png", "PNG"]], value: "jpg" },
        { name: "dpi", label: "Resolution (DPI)", type: "number", value: 150, min: 72, max: 300 },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "pdf_pages" },
      ],
    },
    {
      id: "pdf-from-images",
      category: "pdf-convert",
      title: "JPG / PNG to PDF",
      desc: "Combine one or more images into a clean PDF document with Fit, A4, or Letter page sizing.",
      icon: "doc",
      accent: "#eab308",
      endpoint: "/api/pdf/from-images",
      fileField: "files",
      accept: "image/*",
      multiple: true,
      fields: [
        { name: "page_size", label: "Page size", type: "select", options: [["fit", "Fit to image"], ["a4", "A4"], ["letter", "Letter"]], value: "a4" },
        { name: "margin", label: "Margin (pt)", type: "number", value: 16, min: 0, max: 100 },
        { name: "output_name", label: "Output filename", type: "text", value: "images_document" },
      ],
    },
    {
      id: "pdf-to-word",
      category: "pdf-convert",
      title: "PDF to Word (.docx)",
      desc: "Extract PDF pages and paragraphs into an editable Microsoft Word .docx document.",
      icon: "doc",
      accent: "#3b82f6",
      endpoint: "/api/pdf/to-word",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "document" },
      ],
    },
    {
      id: "pdf-to-text",
      category: "pdf-convert",
      title: "PDF to Text / Markdown",
      desc: "Extract clean readable text or structured Markdown with page headings from any PDF.",
      icon: "doc",
      accent: "#06b6d4",
      endpoint: "/api/pdf/to-text",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "as_markdown", label: "Export as Markdown (.md)", type: "checkbox", value: true },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "extracted" },
      ],
    },
    {
      id: "pdf-edit",
      category: "pdf-edit",
      title: "Edit PDF (Add Text)",
      desc: "Stamp custom text annotations onto any PDF page at exact X/Y coordinates, font size, and color.",
      icon: "edit",
      accent: "#f43f5e",
      endpoint: "/api/pdf/edit",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "page_number", label: "Page number", type: "number", value: 1, min: 1, max: 9999 },
        { name: "text", label: "Text to insert", type: "text", placeholder: "Signed / Approved", required: true },
        { name: "x_pct", label: "X position (%)", type: "number", value: 10, min: 0, max: 95 },
        { name: "y_pct", label: "Y position (%)", type: "number", value: 15, min: 2, max: 98 },
        { name: "font_size", label: "Font size", type: "number", value: 16, min: 8, max: 96 },
        { name: "color", label: "Text color", type: "color", value: "#111111" },
      ],
    },
    {
      id: "pdf-rotate",
      category: "pdf-edit",
      title: "Rotate PDF",
      desc: "Rotate all pages or specific page ranges by 90°, 180°, or 270° clockwise.",
      icon: "rotate",
      accent: "#38bdf8",
      endpoint: "/api/pdf/rotate",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "angle", label: "Rotation angle", type: "select", options: [["90", "90° clockwise"], ["180", "180°"], ["270", "270° clockwise"]], value: "90" },
        { name: "pages", label: "Pages (blank = all, e.g. 1-3)", type: "text", placeholder: "All pages" },
      ],
    },
    {
      id: "pdf-crop",
      category: "pdf-edit",
      title: "Crop PDF",
      desc: "Trim top, right, bottom, and left page margins across every page in a PDF.",
      icon: "crop",
      accent: "#14b8a6",
      endpoint: "/api/pdf/crop",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "top", label: "Top margin trim (pt)", type: "number", value: 24, min: 0, max: 300 },
        { name: "right", label: "Right margin trim (pt)", type: "number", value: 24, min: 0, max: 300 },
        { name: "bottom", label: "Bottom margin trim (pt)", type: "number", value: 24, min: 0, max: 300 },
        { name: "left", label: "Left margin trim (pt)", type: "number", value: 24, min: 0, max: 300 },
      ],
    },
    {
      id: "pdf-watermark",
      category: "pdf-edit",
      title: "Watermark PDF",
      desc: "Add diagonal or straight text watermarks across every PDF page with custom opacity and color.",
      icon: "edit",
      accent: "#f59e0b",
      endpoint: "/api/pdf/watermark",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "text", label: "Watermark text", type: "text", value: "CONFIDENTIAL", required: true },
        { name: "opacity", label: "Opacity (0.05 - 1.0)", type: "number", value: 0.25, step: 0.05, min: 0.05, max: 1 },
        { name: "font_size", label: "Font size", type: "number", value: 48, min: 10, max: 140 },
        { name: "angle", label: "Angle (deg)", type: "number", value: 45, min: -90, max: 90 },
        { name: "color", label: "Color", type: "color", value: "#666666" },
      ],
    },
    {
      id: "pdf-page-numbers",
      category: "pdf-edit",
      title: "Add Page Numbers",
      desc: "Insert clean page numbers (e.g. Page 1 of 10) at header or footer positions across a PDF.",
      icon: "hash",
      accent: "#10b981",
      endpoint: "/api/pdf/page-numbers",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "position", label: "Position", type: "select", options: [["bottom-center", "Bottom center"], ["bottom-right", "Bottom right"], ["bottom-left", "Bottom left"], ["top-right", "Top right"], ["top-center", "Top center"]], value: "bottom-center" },
        { name: "fmt", label: "Format template", type: "text", value: "Page {n} of {total}" },
        { name: "font_size", label: "Font size", type: "number", value: 11, min: 7, max: 32 },
        { name: "start_number", label: "Start number", type: "number", value: 1, min: 1, max: 9999 },
      ],
    },
    {
      id: "pdf-protect",
      category: "pdf-edit",
      title: "Protect PDF",
      desc: "Encrypt your PDF with a password so only authorized readers can open it.",
      icon: "lock",
      accent: "#3b82f6",
      endpoint: "/api/pdf/protect",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "password", label: "Password to set", type: "password", required: true },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "protected" },
      ],
    },
    {
      id: "pdf-unlock",
      category: "pdf-edit",
      title: "Unlock PDF",
      desc: "Remove password encryption from a PDF you own by supplying its current password.",
      icon: "unlock",
      accent: "#0ea5e9",
      endpoint: "/api/pdf/unlock",
      fileField: "file",
      accept: "application/pdf,.pdf",
      multiple: false,
      fields: [
        { name: "password", label: "Current PDF password", type: "password", placeholder: "Enter password if encrypted" },
        { name: "output_name", label: "Custom filename (optional)", type: "text", placeholder: "unlocked" },
      ],
    },
    // Utilities
    {
      id: "util-qr",
      category: "utility",
      title: "QR Code Generator",
      desc: "Create crisp high-resolution PNG QR codes for URLs, Wi-Fi strings, contacts, or plain text.",
      icon: "qr",
      accent: "#10b981",
      endpoint: "/api/util/qr",
      noFile: true,
      fields: [
        { name: "text", label: "URL or text content", type: "text", placeholder: "https://example.com", required: true },
        { name: "box_size", label: "Pixel scale (4-30)", type: "number", value: 12, min: 4, max: 30 },
        { name: "border", label: "Quiet border", type: "number", value: 4, min: 1, max: 10 },
        { name: "fill_color", label: "Foreground color", type: "color", value: "#000000" },
        { name: "back_color", label: "Background color", type: "color", value: "#ffffff" },
      ],
    },
    {
      id: "util-batch-rename",
      category: "utility",
      title: "Batch File Renamer",
      desc: "Rename any batch of files with prefix, suffix, find/replace, numbering, and case rules packed into a ZIP.",
      icon: "rename",
      accent: "#f59e0b",
      endpoint: "/api/util/batch-rename",
      fileField: "files",
      accept: "*/*",
      multiple: true,
      fields: [
        { name: "prefix", label: "New prefix (blank = keep stem)", type: "text", placeholder: "project_asset" },
        { name: "suffix", label: "Suffix (optional)", type: "text", placeholder: "final" },
        { name: "find_text", label: "Find text", type: "text", placeholder: "old" },
        { name: "replace_text", label: "Replace with", type: "text", placeholder: "new" },
        { name: "start_index", label: "Start index", type: "number", value: 1, min: 0, max: 9999 },
        { name: "case_mode", label: "Letter case", type: "select", options: [["keep", "Keep original"], ["lower", "lowercase"], ["upper", "UPPERCASE"]], value: "keep" },
      ],
    },
  ];

  let activeCategory = "all";
  let searchQuery = "";
  let currentTool = null;
  let selectedFiles = [];

  const filterBar = document.getElementById("tool-filters");
  const toolGrid = document.getElementById("tools-grid");
  const searchInput = document.getElementById("tool-search");
  const modal = document.getElementById("tool-modal");
  const modalBackdrop = document.getElementById("tool-modal-backdrop");
  const modalTitle = document.getElementById("tool-modal-title");
  const modalDesc = document.getElementById("tool-modal-desc");
  const modalForm = document.getElementById("tool-modal-form");
  const modalClose = document.getElementById("tool-modal-close");

  if (!filterBar || !toolGrid || !modal) return;

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const u = ["B", "KB", "MB", "GB"];
    let v = bytes;
    let i = 0;
    while (v >= 1024 && i < u.length - 1) {
      v /= 1024;
      i += 1;
    }
    return i === 0 ? `${v} B` : `${v.toFixed(1)} ${u[i]}`;
  }

  function renderFilters() {
    filterBar.innerHTML = CATEGORIES.map(
      (c) =>
        `<button type="button" class="filter-pill ${activeCategory === c.id ? "active" : ""}" data-cat="${c.id}">${escapeHtml(c.label)}</button>`
    ).join("");
    filterBar.querySelectorAll("[data-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeCategory = btn.dataset.cat;
        renderFilters();
        renderGrid();
      });
    });
  }

  function renderGrid() {
    const q = searchQuery.trim().toLowerCase();
    const list = TOOLS.filter((t) => {
      if (activeCategory !== "all" && t.category !== activeCategory) return false;
      if (!q) return true;
      return (
        t.title.toLowerCase().includes(q) ||
        t.desc.toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q)
      );
    });

    if (!list.length) {
      toolGrid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;"><p>No tools matched "${escapeHtml(searchQuery)}".</p></div>`;
      return;
    }

    toolGrid.innerHTML = list
      .map(
        (t) => `
        <button type="button" class="tool-card" data-tool-id="${t.id}">
          <span class="tool-icon" style="color:${t.accent};border-color:${t.accent}44;background:${t.accent}18;" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
              ${ICONS[t.icon] || ICONS.doc}
            </svg>
          </span>
          <h3>${escapeHtml(t.title)}</h3>
          <p>${escapeHtml(t.desc)}</p>
        </button>
      `
      )
      .join("");

    toolGrid.querySelectorAll("[data-tool-id]").forEach((card) => {
      card.addEventListener("click", () => {
        const tool = TOOLS.find((x) => x.id === card.dataset.toolId);
        if (!tool) return;
        if (typeof tool.action === "function") {
          tool.action();
        } else {
          openModal(tool);
        }
      });
    });
  }

  function buildFieldHtml(f) {
    const id = `tf_${f.name}`;
    if (f.type === "checkbox") {
      return `
        <label class="switch-label modal-check">
          <input type="checkbox" id="${id}" name="${f.name}" ${f.value ? "checked" : ""} />
          <span>${escapeHtml(f.label)}</span>
        </label>
      `;
    }
    if (f.type === "select") {
      const opts = (f.options || [])
        .map(
          ([val, label]) =>
            `<option value="${escapeHtml(val)}" ${String(f.value) === String(val) ? "selected" : ""}>${escapeHtml(label)}</option>`
        )
        .join("");
      return `
        <div class="modal-field">
          <label for="${id}">${escapeHtml(f.label)}</label>
          <select id="${id}" name="${f.name}">${opts}</select>
        </div>
      `;
    }
    if (f.type === "range") {
      return `
        <div class="modal-field">
          <label for="${id}">${escapeHtml(f.label)}: <strong id="${id}_val">${f.value}</strong></label>
          <input type="range" id="${id}" name="${f.name}" min="${f.min}" max="${f.max}" value="${f.value}" />
        </div>
      `;
    }
    return `
      <div class="modal-field">
        <label for="${id}">${escapeHtml(f.label)}</label>
        <input
          type="${f.type || "text"}"
          id="${id}"
          name="${f.name}"
          value="${escapeHtml(f.value ?? "")}"
          placeholder="${escapeHtml(f.placeholder ?? "")}"
          ${f.min !== undefined ? `min="${f.min}"` : ""}
          ${f.max !== undefined ? `max="${f.max}"` : ""}
          ${f.step !== undefined ? `step="${f.step}"` : ""}
          ${f.required ? "required" : ""}
        />
      </div>
    `;
  }

  function openModal(tool) {
    currentTool = tool;
    selectedFiles = [];
    modalTitle.textContent = tool.title;
    modalDesc.textContent = tool.desc;

    const dropHtml = tool.noFile
      ? ""
      : `
        <div class="dropzone" id="tool-dropzone">
          <input type="file" id="tool-file-input" accept="${escapeHtml(tool.accept || "*/*")}" ${tool.multiple ? "multiple" : ""} hidden />
          <p class="drop-title">Drop ${tool.multiple ? "files" : "a file"} here or click to browse</p>
          <p class="drop-sub" id="tool-file-summary">Supports ${escapeHtml(tool.accept === "*/*" ? "any file type" : tool.accept)}</p>
        </div>
        <div id="tool-preview" class="tool-preview" hidden></div>
      `;

    modalForm.innerHTML = `
      ${dropHtml}
      <div class="modal-fields-grid">
        ${(tool.fields || []).map(buildFieldHtml).join("")}
      </div>
      <div id="tool-status" class="tool-status" hidden></div>
      <div class="modal-actions">
        <button type="button" class="btn-secondary" id="tool-cancel-btn">Cancel</button>
        <button type="submit" class="btn-primary" id="tool-submit-btn">Process &amp; download</button>
      </div>
    `;

    // Range live label updates
    (tool.fields || [])
      .filter((f) => f.type === "range")
      .forEach((f) => {
        const input = document.getElementById(`tf_${f.name}`);
        const out = document.getElementById(`tf_${f.name}_val`);
        input?.addEventListener("input", () => {
          if (out) out.textContent = input.value;
        });
      });

    // Dropzone bindings
    if (!tool.noFile) {
      const dz = document.getElementById("tool-dropzone");
      const fi = document.getElementById("tool-file-input");
      const summary = document.getElementById("tool-file-summary");
      const preview = document.getElementById("tool-preview");

      const applyFiles = (fileList) => {
        selectedFiles = Array.from(fileList || []);
        if (!selectedFiles.length) return;
        const totalSize = selectedFiles.reduce((a, f) => a + f.size, 0);
        summary.textContent =
          selectedFiles.length === 1
            ? `${selectedFiles[0].name} (${fmtBytes(selectedFiles[0].size)})`
            : `${selectedFiles.length} files selected (${fmtBytes(totalSize)} total)`;
        dz.classList.add("has-file");

        // Show preview for single image
        if (selectedFiles.length === 1 && selectedFiles[0].type.startsWith("image/")) {
          const url = URL.createObjectURL(selectedFiles[0]);
          preview.hidden = false;
          preview.innerHTML = `<img src="${url}" alt="Selected preview" />`;
        } else {
          preview.hidden = true;
          preview.innerHTML = "";
        }
      };

      dz.addEventListener("click", () => fi.click());
      fi.addEventListener("change", () => applyFiles(fi.files));
      dz.addEventListener("dragover", (e) => {
        e.preventDefault();
        dz.classList.add("dragging");
      });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragging"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault();
        dz.classList.remove("dragging");
        applyFiles(e.dataTransfer.files);
      });
    }

    document.getElementById("tool-cancel-btn")?.addEventListener("click", closeModal);
    modalForm.onsubmit = handleSubmit;

    modal.hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeModal() {
    modal.hidden = true;
    document.body.style.overflow = "";
    currentTool = null;
    selectedFiles = [];
  }

  function extractFilename(cdHeader, fallback = "output") {
    if (!cdHeader) return fallback;
    const match = cdHeader.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    return match ? decodeURIComponent(match[1]) : fallback;
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!currentTool) return;
    const statusBox = document.getElementById("tool-status");
    const submitBtn = document.getElementById("tool-submit-btn");

    if (!currentTool.noFile && !selectedFiles.length) {
      statusBox.hidden = false;
      statusBox.className = "tool-status error";
      statusBox.textContent = "Please upload at least one file first.";
      return;
    }

    const fd = new FormData();
    if (!currentTool.noFile) {
      if (currentTool.multiple) {
        selectedFiles.forEach((f) => fd.append(currentTool.fileField || "files", f));
      } else {
        fd.append(currentTool.fileField || "file", selectedFiles[0]);
      }
    }

    (currentTool.fields || []).forEach((f) => {
      const node = document.getElementById(`tf_${f.name}`);
      if (!node) return;
      if (f.type === "checkbox") {
        fd.append(f.name, node.checked ? "true" : "false");
      } else {
        fd.append(f.name, node.value);
      }
    });

    submitBtn.disabled = true;
    submitBtn.textContent = "Processing...";
    statusBox.hidden = true;

    try {
      const res = await fetch(currentTool.endpoint, { method: "POST", body: fd });
      if (!res.ok) {
        let detail = "Processing failed.";
        try {
          const errJson = await res.json();
          detail = errJson.detail || detail;
        } catch {
          // ignore
        }
        throw new Error(detail);
      }

      const blob = await res.blob();
      const filename = extractFilename(res.headers.get("Content-Disposition"), "result");
      const origSize = Number(res.headers.get("X-Original-Size") || 0);
      const outSize = Number(res.headers.get("X-Output-Size") || blob.size);
      const blobUrl = URL.createObjectURL(blob);

      // Auto-trigger download
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();

      let msg = `Done — saved ${filename} (${fmtBytes(outSize)})`;
      if (origSize > 0 && outSize > 0 && outSize < origSize) {
        const pct = Math.round(((origSize - outSize) / origSize) * 100);
        msg = `Done — ${fmtBytes(origSize)} → ${fmtBytes(outSize)} (${pct}% smaller) · ${filename}`;
      }
      statusBox.hidden = false;
      statusBox.className = "tool-status ok";
      statusBox.innerHTML = `<span>${escapeHtml(msg)}</span> <a href="${blobUrl}" download="${escapeHtml(filename)}" class="btn-dl">Save again</a>`;
    } catch (err) {
      statusBox.hidden = false;
      statusBox.className = "tool-status error";
      statusBox.textContent = err.message || "Error processing file.";
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Process & download";
    }
  }

  modalClose?.addEventListener("click", closeModal);
  modalBackdrop?.addEventListener("click", closeModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modal.hidden) closeModal();
  });

  searchInput?.addEventListener("input", () => {
    searchQuery = searchInput.value;
    renderGrid();
  });

  renderFilters();
  renderGrid();
})();
