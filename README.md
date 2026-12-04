# Upscaler AI

A Windows desktop app that upscales images with Real-ESRGAN. Pick an image, choose a model, and review the result with a before/after slider before you save it.

![Tampilan utama](ss/img-app.png)

## Features

- **Before/after slider**: drag the divider to compare the original and the upscaled image.
- **Two models**: *Photo* for real-world images and *Anime / illustration* for drawings.
- **Compare mode**: run both models on the same image and switch between the results with tabs.
- **Review before saving**: results stay in a temporary folder until you choose to save or discard them.
- **Choose where to save**: the result is saved next to the original image by default, and you can change the folder.
- **No setup needed**: no Python or command line required. Just double-click the `.exe`.

## Download

Go to the [Releases](../../releases) page and download the latest `UpscalerFree-v1.0.0.zip`.

## How to Use

1. Extract the zip file to a folder.
2. Double-click `UpscalerAI.exe`.
3. Click **Pilih Gambar** and choose a picture.
4. Choose a model and a scale (2x or 4x).
5. Click **Upscale**, or **Bandingkan Foto dan Anime** to run both models.
6. Check the result in the preview. Drag the slider to compare it with the original.
7. Click **Simpan Hasil Ini** to save it, or **Buang Hasil Ini** to discard it.

Saved files are named like `photo_upscaled4x.png`. If a file with that name already exists, a number is added (`_2`, `_3`, and so on).

## Requirements

- Windows 10 or 11 (64-bit)
- A GPU or graphics driver with **Vulkan** support

## Windows Warning

Windows SmartScreen or Microsoft Defender may warn about `UpscalerAI.exe`. This is a common false positive for apps built with PyInstaller. If you trust the download, click **More info**, then **Run anyway**.

## Credits

The upscaling engine and models come from [Real-ESRGAN-ncnn-vulkan](https://github.com/xinntao/Real-ESRGAN) by xinntao, licensed under the BSD-3-Clause License.
