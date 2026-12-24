/* SPDX-License-Identifier: MPL-2.0 */
/* printf and the standard input and output calls. No terminal is promised: every character goes through B(3Dh), so a program's patch or a
   debugger watching that entry sees it, and the entry itself drops it. */
#include "kernel.h"

void tty_putchar(int c); /* jumps to B(3Dh), the way a program calls it */
void printf_entry(void); /* vectors.s: A(3Fh) */

static void std_out_putchar(int c) { (void)c; }
/* With no terminal fitted: getchar gives 0 at once, gets waits for a line that never comes. */
static int std_in_getchar(void) { return 0; }
static void std_in_gets(char *dst) {
    (void)dst;
    for (;;) __asm__ volatile("");
}
static void std_out_puts(const char *s) {
    if (!s) s = "<NULL>";
    while (*s) tty_putchar((uint8_t)*s++);
}

/* C(19h): the two texts, then the abort through A(B2h) as the table has it. */
static void io_abort(const char *first, const char *second) {
    std_out_puts(first);
    std_out_puts(second);
    ((void (*)(int))A_TABLE[0xb2])(1);
}

/* What one conversion produces; %n counts these characters only. */
typedef struct { int count; } Output;

static void put(Output *out, int c) {
    out->count++;
    tty_putchar(c);
}
static void pad(Output *out, int c, int n) {
    while (n-- > 0) put(out, c);
}

#define LEFT 1
#define SIGN 2
#define SPACE 4
#define ALTERNATE 8
#define ZERO 16

static void put_field(Output *out, const char *prefix, const char *body, int length, int zeros, int flags, int width) {
    int lead = prefix ? (int)strlen(prefix) : 0;
    int room = width - lead - zeros - length;
    if (!(flags & LEFT)) pad(out, ' ', room);
    while (prefix && *prefix) put(out, *prefix++);
    pad(out, '0', zeros);
    for (int i = 0; i < length; i++) put(out, (uint8_t)body[i]);
    if (flags & LEFT) pad(out, ' ', room);
}

static void put_number(Output *out, uint32_t value, int conversion, int flags, int width, int precision) {
    const char *digits = conversion == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
    uint32_t base = conversion == 'o' ? 8 : conversion == 'x' || conversion == 'X' || conversion == 'p' ? 16 : 10;
    const char *prefix = 0;
    if (conversion == 'd' || conversion == 'i') {
        if ((int)value < 0) {
            value = 0u - value;
            prefix = "-";
        } else if (flags & SIGN) {
            prefix = "+";
        } else if (flags & SPACE) {
            prefix = " ";
        }
    } else if ((flags & ALTERNATE) && value) {
        prefix = conversion == 'o' ? "0" : conversion == 'X' ? "0X" : base == 16 ? "0x" : 0;
    }
    char text[12];
    int length = 0;
    if (value || precision != 0) do {
            text[sizeof text - ++length] = digits[value % base];
            value /= base;
        } while (value);
    int zeros = precision > length ? precision - length : 0;
    if (precision < 0 && (flags & ZERO) && !(flags & LEFT)) {
        int want = width - length - (prefix ? (int)strlen(prefix) : 0);
        zeros = want > 0 ? want : 0;
    }
    put_field(out, prefix, text + sizeof text - length, length, zeros, flags, width);
}

static int decimal(const char **at, const uint32_t **args) {
    if (**at == '*') {
        ++*at;
        return (int)*(*args)++;
    }
    int n = 0;
    while (**at >= '0' && **at <= '9') n = n * 10 + *(*at)++ - '0';
    return n;
}

/* `args`: the argument words after the format, in order. */
int printf_core(const char *format, const uint32_t *args) {
    Output out = {0};
    while (format && *format) {
        if (*format != '%') {
            tty_putchar((uint8_t)*format++); /* printed, not counted */
            continue;
        }
        format++;
        int flags = 0;
        for (;; format++) {
            if (*format == '-') flags |= LEFT;
            else if (*format == '+') flags |= SIGN;
            else if (*format == ' ') flags |= SPACE;
            else if (*format == '#') flags |= ALTERNATE;
            else if (*format == '0') flags |= ZERO;
            else break;
        }
        int width = decimal(&format, &args), precision = -1;
        if (width < 0) {
            width = -width;
            flags |= LEFT;
        }
        if (*format == '.') {
            format++;
            precision = decimal(&format, &args);
        }
        while (*format == 'l' || *format == 'h' || *format == 'L') format++;
        if (!*format) break;
        int conversion = *format++;
        switch (conversion) {
        case 'd': case 'i': case 'u': case 'o': case 'x': case 'X': case 'p':
            put_number(&out, *args++, conversion, flags, width, precision);
            break;
        case 'c': {
            char c = (char)*args++;
            put_field(&out, 0, &c, 1, 0, flags, width);
            break;
        }
        case 's': {
            const char *s = (const char *)*args++;
            if (!s) s = "(null)";
            int length = 0;
            while (s[length] && (precision < 0 || length < precision)) length++;
            put_field(&out, 0, s, length, 0, flags, width);
            break;
        }
        case 'n':
            *(int *)*args++ = out.count;
            break;
        default:
            put(&out, conversion);
            break;
        }
    }
    return out.count;
}

void printf_install(void) {
    setA(0x3f, printf_entry);
    setB(0x3c, std_in_getchar);
    setB(0x3d, std_out_putchar);
    setB(0x3e, std_in_gets);
    setB(0x3f, std_out_puts);
    setC(0x19, io_abort);
}
