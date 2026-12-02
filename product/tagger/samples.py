"""Draw three made up slices with no patient data."""

from PIL import Image, ImageDraw, ImageFilter


def write_samples(folder):
    chest = Image.new("L", (256, 256), 4)
    draw = ImageDraw.Draw(chest)
    draw.ellipse((18, 60, 238, 203), fill=142, outline=75, width=5)
    draw.ellipse((34, 78, 115, 182), fill=23)
    draw.ellipse((139, 77, 224, 184), fill=23)
    draw.ellipse((93, 102, 159, 169), fill=167)
    draw.ellipse((112, 148, 143, 176), fill=213)

    abdomen = Image.new("L", (256, 256), 4)
    draw = ImageDraw.Draw(abdomen)
    draw.ellipse((26, 63, 230, 197), fill=92, outline=55, width=4)
    draw.ellipse((37, 77, 132, 154), fill=141)
    draw.ellipse((157, 92, 212, 163), fill=125)
    draw.ellipse((109, 111, 153, 142), fill=16)
    draw.ellipse((109, 150, 148, 179), fill=199)
    draw.ellipse((120, 156, 138, 170), fill=117)

    head = Image.new("L", (256, 256), 4)
    draw = ImageDraw.Draw(head)
    draw.ellipse((53, 28, 203, 228), fill=182)
    draw.ellipse((61, 37, 195, 219), fill=92)
    draw.ellipse((70, 49, 186, 208), fill=109)
    draw.line(((128, 55), (127, 91), (129, 118), (128, 202)), fill=69, width=2)
    draw.polygon(((110, 98), (126, 119), (108, 134), (111, 113)), fill=54)
    draw.polygon(((146, 98), (130, 119), (148, 134), (145, 113)), fill=54)

    pictures = []
    for label, image in (("CHEST", chest), ("ABDOMEN", abdomen), ("HEAD", head)):
        path = folder / f"sample_{label.lower()}.bmp"
        image.filter(ImageFilter.GaussianBlur(1.1)).convert("RGB").save(path)
        pictures.append((path, label))
    return pictures
