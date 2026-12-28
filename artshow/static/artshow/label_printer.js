import * as webzlp from 'https://cdn.jsdelivr.net/npm/webzlp@2.0.4/dist/webzlp.js';

const supportedPrinters = [
    { vendorId: 0x0A5F },  // Zebra Technologies
];

const LABEL_WIDTH_INCHES = 1.75;
const LABEL_HEIGHT_INCHES = 0.75;
const BASE_DPI = 203;
const LABEL_FONT_FAMILY = 'sans-serif';

function isSupported(device) {
    for (const printer of supportedPrinters) {
        if (device.vendorId === printer.vendorId &&
            (printer.productId === undefined || device.productId === printer.productId)) {
            return true;
        }
    }
    return false;
}

let labelPrinterStatus = null;
let selectedDevice = null;

function setLabelPrinterStatus(message) {
    if (labelPrinterStatus !== null) {
        labelPrinterStatus.textContent = message;
    }
}

export function setUpLabelPrinter(statusElementId) {
    labelPrinterStatus = document.getElementById(statusElementId);

    if (!navigator.usb) {
        setLabelPrinterStatus('WebUSB is not supported in this browser.');
        return;
    }

    navigator.usb.getDevices().then((devices) => {
        for (const device of devices) {
            if (isSupported(device)) {
                selectedDevice = device;
                setLabelPrinterStatus('Label printer ready.');
                break;
            }
        }
    });

    navigator.usb.addEventListener('connect', (e) => {
        if (selectedDevice === null && isSupported(e.device)) {
            selectedDevice = e.device;
            setLabelPrinterStatus('Label printer ready.');
        }
    });

    navigator.usb.addEventListener('disconnect', (e) => {
        if (selectedDevice === e.device) {
            selectedDevice = null;
            setLabelPrinterStatus('Label printer disconnected.');
        }
    });
}

function getLabelMetrics(dpi) {
    const resolvedDpi = dpi || BASE_DPI;
    return {
        dpi: resolvedDpi,
        width: Math.round(LABEL_WIDTH_INCHES * resolvedDpi),
        height: Math.round(LABEL_HEIGHT_INCHES * resolvedDpi),
        scale: resolvedDpi / BASE_DPI,
    };
}

function createLabelCanvas(width, height) {
    const canvas = typeof OffscreenCanvas !== 'undefined'
        ? new OffscreenCanvas(width, height)
        : Object.assign(document.createElement('canvas'), { width, height });
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, width, height);
    ctx.fillStyle = '#000000';
    return { canvas, ctx };
}

function truncateTextToWidth(ctx, text, maxWidth) {
    if (ctx.measureText(text).width <= maxWidth) {
        return text;
    }
    const ellipsis = '\u2026';
    let end = text.length;
    while (end > 0 && ctx.measureText(text.slice(0, end) + ellipsis).width > maxWidth) {
        end -= 1;
    }
    return text.slice(0, end).trimEnd() + ellipsis;
}

function wrapTextToLines(ctx, text, maxWidth, maxLines) {
    const normalized = String(text ?? '').trim().replace(/\s+/g, ' ');
    if (!normalized) {
        return [];
    }
    if (maxLines <= 1) {
        return [truncateTextToWidth(ctx, normalized, maxWidth)];
    }

    const words = normalized.split(' ');
    const lines = [];
    let currentLine = '';

    for (let i = 0; i < words.length; i++) {
        const word = words[i];
        const candidate = currentLine ? `${currentLine} ${word}` : word;
        if (ctx.measureText(candidate).width <= maxWidth) {
            currentLine = candidate;
            continue;
        }

        if (lines.length === maxLines - 1) {
            const remainder = [currentLine, ...words.slice(i)].filter(Boolean).join(' ');
            lines.push(truncateTextToWidth(ctx, remainder, maxWidth));
            return lines;
        }

        if (currentLine) {
            lines.push(currentLine);
            currentLine = '';
            i -= 1;
        } else {
            // Single word wider than maxWidth: split by characters across lines.
            let splitAt = word.length;
            while (splitAt > 1 && ctx.measureText(word.slice(0, splitAt)).width > maxWidth) {
                splitAt -= 1;
            }
            lines.push(word.slice(0, splitAt));
            words[i] = word.slice(splitAt);
            i -= 1;
        }
    }

    if (currentLine) {
        lines.push(currentLine);
    }
    return lines;
}

function fitFontSize(ctx, text, maxWidth, maxFontSize, weight) {
    const prefix = weight ? `${weight} ` : '';
    ctx.font = `${prefix}${maxFontSize}px ${LABEL_FONT_FAMILY}`;
    const measured = ctx.measureText(text).width;
    if (measured <= maxWidth || measured === 0) {
        return maxFontSize;
    }
    const scaled = Math.max(8, Math.floor(maxFontSize * (maxWidth / measured)));
    ctx.font = `${prefix}${scaled}px ${LABEL_FONT_FAMILY}`;
    return scaled;
}

export function renderPieceStickerImageData(sticker, dpi = BASE_DPI) {
    const { width, height, scale } = getLabelMetrics(dpi);
    const { ctx } = createLabelCanvas(width, height);

    const leftX = Math.round(14 * scale);
    const leftColumnWidth = Math.round(284 * scale);

    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';

    // Artist name (single line, bold)
    const artistFontSize = Math.round(20 * scale);
    ctx.font = `bold ${artistFontSize}px ${LABEL_FONT_FAMILY}`;
    const artistName = truncateTextToWidth(ctx, String(sticker.artistName ?? '').trim(), leftColumnWidth);
    ctx.fillText(artistName, leftX, Math.round(18 * scale));

    // Piece title (up to 2 wrapped lines)
    const titleFontSize = Math.round(20 * scale);
    ctx.font = `${titleFontSize}px ${LABEL_FONT_FAMILY}`;
    const titleLines = wrapTextToLines(ctx, sticker.pieceName, leftColumnWidth, 2);
    const titleStartY = Math.round(52 * scale);
    const titleLineHeight = Math.round(25 * scale);
    for (let i = 0; i < titleLines.length; i++) {
        ctx.fillText(titleLines[i], leftX, titleStartY + i * titleLineHeight);
    }

    // Media (single line)
    const mediaFontSize = Math.round(19 * scale);
    ctx.font = `${mediaFontSize}px ${LABEL_FONT_FAMILY}`;
    const mediaText = truncateTextToWidth(ctx, String(sticker.media ?? '').trim(), leftColumnWidth);
    ctx.fillText(mediaText, leftX, Math.round(118 * scale));

    // Vertical piece ID on the right edge (fits 3-digit artist IDs 100-199+ cleanly)
    const pieceCode = `${sticker.artistId}-${sticker.pieceId}`;
    const idCenterX = Math.round(327 * scale);
    const idCenterY = Math.round(79 * scale);
    const maxVerticalSpan = height - Math.round(24 * scale);
    const maxIdFontSize = Math.round(32 * scale);

    ctx.save();
    ctx.translate(idCenterX, idCenterY);
    ctx.rotate(Math.PI / 2);
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    fitFontSize(ctx, pieceCode, maxVerticalSpan, maxIdFontSize, 'bold');
    ctx.fillText(pieceCode, 0, 0);
    ctx.restore();

    return ctx.getImageData(0, 0, width, height);
}

export function renderBidStickerImageData(bidderId, dpi = BASE_DPI) {
    const { width, height, scale } = getLabelMetrics(dpi);
    const { ctx } = createLabelCanvas(width, height);

    const textBaselineY = Math.round(98 * scale);

    // Bidder ID on the left half (aligned with the dollar sign baseline)
    const bidderText = String(bidderId ?? '');
    const idCenterX = Math.round(84 * scale);
    const maxIdWidth = Math.round(132 * scale);
    const maxIdFontSize = Math.round(50 * scale);

    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    fitFontSize(ctx, bidderText, maxIdWidth, maxIdFontSize, 'bold');
    ctx.fillText(bidderText, idCenterX, textBaselineY);

    // Dollar sign and bid write-in line on the right half
    const bidLeftX = Math.round(160 * scale);
    const dollarFontSize = Math.round(44 * scale);
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.font = `bold ${dollarFontSize}px ${LABEL_FONT_FAMILY}`;
    ctx.fillText('$', bidLeftX, textBaselineY);

    const lineY = Math.round(108 * scale);
    const lineWidth = Math.round(175 * scale);
    const lineHeight = Math.max(1, Math.round(5 * scale));
    ctx.fillRect(bidLeftX, lineY, lineWidth, lineHeight);

    return ctx.getImageData(0, 0, width, height);
}

export function buildPieceStickersDocument(printer, stickers) {
    const dpi = printer.printerOptions.dpi || BASE_DPI;
    const doc = printer.getLabelDocument();

    for (let i = 0; i < stickers.length; i++) {
        if (i > 0) {
            doc.startNewLabel();
        }
        // WebZLP's AddImage advances verticalOffset and StartLabel does not reset it.
        doc.resetOffset();
        doc.addImageFromImageData(renderPieceStickerImageData(stickers[i], dpi));
        if (i < stickers.length - 1) {
            doc.andThen(new webzlp.PrintCommand(1, 0));
        } else {
            doc.addPrintCmd(1);
        }
    }

    return doc.finalize();
}

export function buildBidStickersDocument(printer, bidderId, count) {
    const dpi = printer.printerOptions.dpi || BASE_DPI;
    const imageData = renderBidStickerImageData(bidderId, dpi);
    return printer.getLabelDocument()
        .resetOffset()
        .addImageFromImageData(imageData)
        .addPrintCmd(count)
        .finalize();
}

async function withLabelPrinter(callback) {
    if (!navigator.usb) {
        setLabelPrinterStatus('WebUSB is not supported in this browser.');
        return;
    }

    if (selectedDevice === null) {
        try {
            selectedDevice = await navigator.usb.requestDevice({ filters: supportedPrinters });
            setLabelPrinterStatus('Label printer ready.');
        } catch (e) {
            setLabelPrinterStatus('No printer selected.');
            return;
        }
    }

    setLabelPrinterStatus('Connecting to label printer...');
    let printer = null;
    try {
        printer = await webzlp.LabelPrinter.fromUSBDevice(selectedDevice, { debug: false });
        printer.addEventListener('reportedError', (e) => {
            console.error('Label printer reported error:', e.detail);
        });
        setLabelPrinterStatus('Printing...');
        await callback(printer);
        setLabelPrinterStatus('Label printer ready.');
    } catch (e) {
        console.error('Label printing failed:', e);
        setLabelPrinterStatus(`Label printer error: ${e.message || e}`);
    } finally {
        if (printer !== null) {
            await printer.dispose();
        }
    }
}

export async function printPieceStickers(stickers) {
    if (!stickers || stickers.length === 0) {
        return;
    }

    await withLabelPrinter(async (printer) => {
        const doc = buildPieceStickersDocument(printer, stickers);
        await printer.sendDocument(doc);
    });
}

export async function printBidStickers(bidderId, count) {
    const stickerCount = Number(count);
    if (bidderId === null || bidderId === undefined || !Number.isInteger(stickerCount) || stickerCount < 1) {
        return;
    }

    await withLabelPrinter(async (printer) => {
        const doc = buildBidStickersDocument(printer, bidderId, stickerCount);
        await printer.sendDocument(doc);
    });
}
