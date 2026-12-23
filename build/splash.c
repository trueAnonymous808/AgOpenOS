/* Puts the logo on the screen while the system starts: aow-splash PICTURE.ppm
   Writes to the frame buffer, once, and ends. No picture is no error: the start goes on without it. */
#include <fcntl.h>
#include <linux/fb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	int w, h, max;
	FILE *f = argc > 1 ? fopen(argv[1], "rb") : NULL;
	if (!f || fscanf(f, "P6 %d %d %d", &w, &h, &max) != 3 || max != 255 || w < 2 || h < 2 || w > 4096 || h > 4096)
		return 0;
	fgetc(f);
	unsigned char *pic = malloc((size_t)w * h * 3);
	if (!pic || fread(pic, 3, (size_t)w * h, f) != (size_t)w * h)
		return 0;

	struct fb_var_screeninfo v;
	struct fb_fix_screeninfo x;
	int fd = open("/dev/fb0", O_RDWR | O_CLOEXEC);
	if (fd < 0 || ioctl(fd, FBIOGET_VSCREENINFO, &v) || ioctl(fd, FBIOGET_FSCREENINFO, &x))
		return 0;
	int bytes = v.bits_per_pixel / 8, sw = v.xres, sh = v.yres;
	if (x.visual != FB_VISUAL_TRUECOLOR || (bytes != 2 && bytes != 4) || sw < 320 || sh < 200)
		return 0;
	unsigned char *mem = mmap(NULL, x.smem_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
	if (mem == MAP_FAILED || ((size_t)v.yoffset + sh) * x.line_length > x.smem_len)
		return 0;
	unsigned char *screen = mem + (size_t)v.yoffset * x.line_length + (size_t)v.xoffset * bytes;

	/* The logo is the square at the top of the picture, the name is under it. The logo takes a third of
	   the shorter side and stands in the middle. */
	int tw = (sw < sh ? sw : sh) / 3, th = (int)((long)tw * h / w);
	int left = (sw - tw) / 2, top = (sh - tw) / 2;
	unsigned char *line = malloc((size_t)sw * bytes);
	if (!line)
		return 0;
	for (int y = 0; y < sh; y++) {
		memset(line, 0, (size_t)sw * bytes);
		if (y >= top && y < top + th) {
			long py = (long)(y - top) * (h - 1) * 256 / th;
			int y0 = py >> 8, fy = py & 255;
			for (int i = 0; i < tw; i++) {
				long px = (long)i * (w - 1) * 256 / tw;
				int x0 = px >> 8, fx = px & 255;
				const unsigned char *a = pic + ((size_t)y0 * w + x0) * 3, *b = a + (size_t)w * 3;
				unsigned c[3];
				for (int k = 0; k < 3; k++)
					c[k] = ((a[k] * (256 - fx) + a[k + 3] * fx) * (256 - fy) + (b[k] * (256 - fx) + b[k + 3] * fx) * fy) >> 16;
				unsigned p = c[0] >> (8 - v.red.length) << v.red.offset | c[1] >> (8 - v.green.length) << v.green.offset
					| c[2] >> (8 - v.blue.length) << v.blue.offset;
				memcpy(line + (size_t)(left + i) * bytes, &p, bytes);
			}
		}
		memcpy(screen + (size_t)y * x.line_length, line, (size_t)sw * bytes);
	}
	return 0;
}
