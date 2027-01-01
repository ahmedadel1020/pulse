// The GDI+ header is for C++ only, so this declares the few functions of its C interface used here.
#ifndef KINETO_GDIPLUS_FLAT_H
#define KINETO_GDIPLUS_FLAT_H

#include <windows.h>

typedef struct GpGraphics GpGraphics;
typedef struct GpPath GpPath;
typedef struct GpPen GpPen;
typedef struct GpBrush GpBrush;
typedef struct GpImage GpImage;
typedef struct { float x, y; } GpPointF;
typedef struct { float x, y, w, h; } GpRectF;
typedef struct { UINT32 version; void *debug; BOOL no_thread; BOOL no_codecs; } GpStartupInput;

#define GP_RGB32 0x22009   // Blue, green, red, and an unused byte.
#define GP_PARGB32 0xE200B // With alpha, which the colors are multiplied by.

int WINAPI GdiplusStartup(ULONG_PTR *token, const GpStartupInput *input, void *output);
int WINAPI GdipCreateBitmapFromScan0(INT w, INT h, INT stride, INT format, BYTE *bits, GpImage **out);
int WINAPI GdipGetImageGraphicsContext(GpImage *image, GpGraphics **out);
int WINAPI GdipSaveImageToFile(GpImage *image, const WCHAR *path, const CLSID *encoder, const void *params);
int WINAPI GdipDisposeImage(GpImage *image);
int WINAPI GdipDrawImageRectI(GpGraphics *g, GpImage *image, INT x, INT y, INT w, INT h);
int WINAPI GdipSetInterpolationMode(GpGraphics *g, int mode);
int WINAPI GdipSetPixelOffsetMode(GpGraphics *g, int mode);
int WINAPI GdipDeleteGraphics(GpGraphics *g);
int WINAPI GdipTranslateWorldTransform(GpGraphics *g, float dx, float dy, int order);
int WINAPI GdipResetWorldTransform(GpGraphics *g);
int WINAPI GdipSetSmoothingMode(GpGraphics *g, int mode);
int WINAPI GdipCreatePath(int fill_mode, GpPath **out);
int WINAPI GdipCreatePath2(const GpPointF *points, const BYTE *types, INT count, int fill_mode, GpPath **out);
int WINAPI GdipAddPathArc(GpPath *path, float x, float y, float w, float h, float start, float sweep);
int WINAPI GdipClosePathFigure(GpPath *path);
int WINAPI GdipGetPathWorldBounds(GpPath *path, GpRectF *out, const void *matrix, const GpPen *pen);
int WINAPI GdipDeletePath(GpPath *path);
int WINAPI GdipCreatePen1(DWORD argb, float width, int unit, GpPen **out);
int WINAPI GdipSetPenLineJoin(GpPen *pen, int join);
int WINAPI GdipDeletePen(GpPen *pen);
int WINAPI GdipCreateSolidFill(DWORD argb, GpBrush **out);
int WINAPI GdipDeleteBrush(GpBrush *brush);
int WINAPI GdipDrawPath(GpGraphics *g, GpPen *pen, GpPath *path);
int WINAPI GdipFillPath(GpGraphics *g, GpBrush *brush, GpPath *path);

// Starts GDI+ on the first call. Returns whether it can be used. In subtitle_overlay.c.
int kw_gdiplus_ready(void);

#endif
