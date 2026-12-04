// Made by make.py: the right answers of the exact check, as CRC-32 sums of the engine's three outputs for each generated frame
enum { EXACT_W = 1920, EXACT_H = 1080, EXACT_FRAMES = 4, EXACT_SUMS = 3 };
static const uint32_t EXACT[EXACT_SUMS][3] = {
    {0x07a0f242u, 0x03e15651u, 0x7cb273b6u},   // frame 1
    {0xce3aad20u, 0x79124cfcu, 0x3d258757u},   // frame 2
    {0x4dfb6825u, 0x17a47b6du, 0x33192983u},   // frame 3
};
