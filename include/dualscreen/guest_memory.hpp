#pragma once
#include <cstddef>
#include <cstdint>
#include <vector>

namespace dsn {

// One 32-bit guest address space reserved in a 64-bit host process.
// Only explicitly mapped pages are committed; unmapped access faults.
class GuestMemory {
public:
    GuestMemory();
    ~GuestMemory();
    GuestMemory(const GuestMemory&) = delete;
    GuestMemory& operator=(const GuestMemory&) = delete;

    std::size_t page_size() const noexcept { return page_size_; }
    std::uint8_t* base() const noexcept { return base_; }
    void map(std::uint32_t address, std::size_t size, bool writable,
             const std::vector<std::uint8_t>& initial = {});
    bool readable(std::uint32_t address, std::size_t size) const noexcept;
    bool writable(std::uint32_t address, std::size_t size) const noexcept;
    std::uint8_t read8(std::uint32_t address) const;
    std::uint32_t read32(std::uint32_t address) const;
    void write32(std::uint32_t address, std::uint32_t value);

private:
    struct Region { std::uint64_t start, end; bool writable; };
    bool contains(std::uint32_t address, std::size_t size, bool write) const noexcept;
    std::uint8_t* base_{};
    std::size_t page_size_{};
    std::vector<Region> regions_;
};
}
