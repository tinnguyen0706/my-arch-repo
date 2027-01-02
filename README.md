# Personal Arch Linux Repository (x86-64-v3 & x86-64-v4)

Kho lưu trữ gói nhị phân tự động xây dựng bằng GitHub Actions và phân phối qua VPS riêng (`arch.tinhiem.id.vn`), hỗ trợ tối ưu hóa cho kiến trúc x86-64-v3 và x86-64-v4.

Gói `oh-my-pi` 19.9.2-2 có hook context động dùng chung cho core, qua patch nguyên bản từ commit `e00268214ac6e2eb1803e3cfb8f0d48bf0b94086` của fork `/home/tinhiem/Projects/omp-auto/oh-my-pi`, dựa trên upstream v19.9.2 (`7b1cdd452dae9650787ed1a42058ea1ee646d643`). Gói được ghim cập nhật thủ công: mỗi lần nâng phiên bản phải rebase patch và kiểm chứng lại. Tích hợp Sub2API cần companion extension ở commit `9bf1475967`, được giữ riêng; gói không cài hoặc tự nạp extension này.

---

## Cấu hình pacman.conf

Thêm cấu hình sau vào `/etc/pacman.conf`:

### x86-64-v3 (AVX2)
```ini
[tinhiem]
SigLevel = Optional TrustAll
Server = https://arch.tinhiem.id.vn/
```

### x86-64-v4 (AVX-512)
```ini
[tinhiem-v4]
SigLevel = Optional TrustAll
Server = https://arch.tinhiem.id.vn/
```

Cập nhật database:
```bash
sudo pacman -Sy
```
