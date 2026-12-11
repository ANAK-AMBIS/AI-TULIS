# AI TULIS

Resume tulisan tangan otomatis. Masukkan folder materi (pptx, pdf, docx, txt, gambar), AI menulis resumenya dengan gaya bahasa mahasiswa, lalu hasilnya digambar dengan font tulisan tanganmu di atas kertas pilihan.
<div align="center">
  <img src="resume_1.png" width="350">
  <img width="1520" height="600" alt="header-fixed" src="https://github.com/user-attachments/assets/c0ebae1b-28b1-43c6-8d07-9bff3b352b08" />
</div>

Hasil ada di `output/<nama_folder_materi>/`: halaman PNG, PDF, dan `teks.md`.

## Cara pakai

1. Pasang Python 3.10+ (centang "Add python.exe to PATH").
2. Taruh font tulisan tanganmu (`.ttf`) di `template-tulisan/`.
3. Taruh materi di `materi/<nama_materi>/` (1 file = 1 materi).
4. Klik dua kali `AI-TULIS.bat`, lalu isi nama, NIM, tulisan tangan, kertas, folder materi, dan API yang kompatibel dengan OpenAI (base URL, API key, model).

Panduan lengkap ada di [CARA-PAKAI.txt](CARA-PAKAI.txt).
