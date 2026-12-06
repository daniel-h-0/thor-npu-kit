package thornpu.app;

/**
 * The self-test's picture (selftest/frame.c, save(), up to self-test 3) ends with an IEND chunk whose checksum is 0: zlib's crc32() returns 0 when
 * it is handed no data, and IEND has none. Desktop viewers ignore that; Android's decoder can refuse the whole picture. IEND's checksum is always
 * the same four bytes, so only that one is put right here; a wrong checksum anywhere else is left alone, as the sign of a damaged file it is.
 */
final class Png {
    private static final byte[] SIGNATURE = {(byte) 0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
    private static final byte[] IEND = {0, 0, 0, 0, 'I', 'E', 'N', 'D'};
    private static final byte[] IEND_CRC = {(byte) 0xAE, 0x42, 0x60, (byte) 0x82};

    private Png() {
    }

    /** Puts IEND's checksum right in place if a PNG ends with a zero-length IEND chunk; returns whether it changed anything. */
    static boolean fixEnd(byte[] b) {
        if (b == null || b.length < SIGNATURE.length + 12) {
            return false;
        }
        for (int i = 0; i < SIGNATURE.length; i++) {
            if (b[i] != SIGNATURE[i]) {
                return false;
            }
        }
        int end = b.length - 12;
        for (int i = 0; i < IEND.length; i++) {
            if (b[end + i] != IEND[i]) {
                return false;
            }
        }
        boolean changed = false;
        for (int i = 0; i < 4; i++) {
            if (b[end + 8 + i] != IEND_CRC[i]) {
                b[end + 8 + i] = IEND_CRC[i];
                changed = true;
            }
        }
        return changed;
    }
}
