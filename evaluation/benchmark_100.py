"""Twenty C++ scenario families with two correct and three faulty variants each."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    topic: str
    name: str
    problem: str
    code: str
    expected: tuple[int, int, int, int, int]
    correct: str
    faulty: str
    bug: str
    aliases: tuple[str, ...] = ()
    header: str = ""
    difficulty: str = "basic"

    def cases(self):
        for index, expected in enumerate(self.expected):
            clean = index < 2
            source = self.code.replace("@n@", str(index + 2)).replace(
                "@variant@", self.correct if clean else self.faulty,
            )
            yield {
                "id": f"{self.topic}.{self.name}.{index + 1:02}",
                "topic": self.topic,
                "family": self.name,
                "title": self.name.replace("_", " "),
                "problem": self.problem,
                "source_code": "#include <cstdio>\n" + self.header + source.strip(),
                "test_cases": [{"name": "sample", "expected_output": str(expected)}],
                "expected_bug": None if clean else self.bug,
                "acceptable_bugs": [] if clean else list(self.aliases),
                "difficulty": self.difficulty,
                "is_correct": clean,
                "provenance": "Authored template with an explicit single mutation; peer review pending.",
            }


SCENARIOS = (
    Scenario("control", "inclusive_sum", "In tổng các số từ 1 đến n, kể cả n.", """
int main() { int n = @n@, sum = 0;
    for (int i = 1; i @variant@ n; ++i) sum += i;
    std::printf("%d", sum);
}""", (3, 6, 10, 15, 21), "<=", "<", "bug.off_by_one", ("bug.wrong_loop_condition",)),
    Scenario("control", "for_initial_index", "In số lần lặp cần để xử lý đủ n phần tử, bắt đầu từ phần tử 0.", """
int main() { int n = @n@, count = 0;
    for (int i = @variant@; i < n; ++i) ++count;
    std::printf("%d", count);
}""", (2, 3, 4, 5, 6), "0", "1", "bug.wrong_loop_init", ("bug.off_by_one",)),
    Scenario("control", "while_progress", "Dùng vòng while để tăng i từ 0 đến n, sau đó in i.", """
int main() { int n = @n@, i = 0;
    while (i < n) { @variant@ }
    std::printf("%d", i);
}""", (2, 3, 4, 5, 6), "++i;", "", "bug.missing_loop_update",
             ("bug.infinite_loop", "bug.wrong_loop_condition")),
    Scenario("control", "branch_return", "Viết hàm trả về trị tuyệt đối của số nguyên đã cho.", """
int absolute(int x) { if (x >= 0) return x; @variant@ }
int main() { std::printf("%d", absolute(-@n@)); }
""", (2, 3, 4, 5, 6), "return -x;", "", "bug.missing_return"),
    Scenario("control", "factorial_base", "Dùng đệ quy để tính n! với 0! = 1.", """
int fact(int n) { if (n == 0) return @variant@; return n * fact(n - 1); }
int main() { std::printf("%d", fact(@n@)); }
""", (2, 6, 24, 120, 720), "1", "0", "bug.wrong_base_case"),

    Scenario("pointers", "optional_value", "Đọc qua con trỏ tùy chọn và in -1 khi thiếu giá trị.", """
int read(const int* p) { @variant@ return *p; }
int main() { int value = @n@; const int* p = value < 0 ? &value : nullptr; std::printf("%d", read(p)); }
""", (-1, -1, -1, -1, -1), "if (!p) return -1;", "", "bug.null_dereference"),
    Scenario("pointers", "output_parameter", "Hàm ghi n vào biến mà con trỏ đầu ra trỏ tới.", """
void write(int* out, int n) { *out = n; }
int main() { int value = 0; int* out = @variant@; write(out, @n@); std::printf("%d", value); }
""", (2, 3, 4, 5, 6), "&value", "nullptr", "bug.null_dereference"),
    Scenario("pointers", "optional_record", "In trường value của bản ghi, hoặc 0 nếu con trỏ bản ghi rỗng.", """
struct Record { int value; };
int read(const Record* p) { @variant@ return p->value; }
int main() { Record item{@n@}; const Record* p = item.value > 0 ? nullptr : &item; std::printf("%d", read(p)); }
""", (0, 0, 0, 0, 0), "if (p == nullptr) return 0;", "", "bug.null_dereference"),
    Scenario("pointers", "one_past_pointer", "Dùng con trỏ để đọc phần tử cuối của mảng dài n.", """
int main() { int a[@n@] = {}; a[@n@ - 1] = @n@; int* end = a + @n@;
    int* last = @variant@; std::printf("%d", *last);
}""", (2, 3, 4, 5, 6), "end - 1", "end", "bug.array_out_of_bounds", ("bug.off_by_one",)),
    Scenario("pointers", "pointer_index", "Đọc phần tử thứ hai qua con trỏ bắt đầu mảng.", """
int main() { int a[@n@] = {1, @n@}; int* p = a;
    std::printf("%d", *(p + @variant@));
}""", (2, 3, 4, 5, 6), "1", "sizeof(a) / sizeof(a[0])",
             "bug.array_out_of_bounds"),

    Scenario("structures", "array_last", "In phần tử cuối của mảng có n phần tử.", """
int main() { int a[@n@] = {}; a[@n@ - 1] = @n@; int n = @n@;
    std::printf("%d", a[@variant@]);
}""", (2, 3, 4, 5, 6), "n - 1", "n", "bug.array_out_of_bounds", ("bug.off_by_one",)),
    Scenario("structures", "vector_last", "In phần tử cuối của vector có n bản sao của n.", """
int main() { int n = @n@; std::vector<int> a(n, n);
    std::printf("%d", a[@variant@]);
}""", (2, 3, 4, 5, 6), "a.size() - 1", "a.size()", "bug.vector_out_of_range",
             ("bug.array_out_of_bounds", "bug.off_by_one"), "#include <vector>\n", "intermediate"),
    Scenario("structures", "binary_search", "Tìm khóa n-1 không có trong mảng đã sắp xếp, in -1 nếu không thấy.", """
int main() { int n = @n@, a[] = {n, n + 3, n + 6}, key = n - 1;
    int left = 0, right = 2, pos = -1;
    while (left <= right) {
        int mid = (left + right) / 2;
        if (a[mid] == key) { pos = mid; break; }
        if (a[mid] < key) left = mid + 1; else right = @variant@;
    }
    std::printf("%d", pos);
}""", (-1, -1, -1, -1, -1), "mid - 1", "mid", "bug.wrong_loop_condition",
             ("bug.infinite_loop", "bug.off_by_one"), difficulty="intermediate"),
    Scenario("structures", "bubble_pass", "Thực hiện một lượt nổi bọt trên mảng theo thứ tự tăng dần rồi in phần tử cuối.", """
int main() { int n = @n@, a[] = {n, n - 1, n - 2};
    for (int i = 0; i @variant@ 2; ++i) {
        if (a[i] > a[i + 1]) { int t = a[i]; a[i] = a[i + 1]; a[i + 1] = t; }
    }
    std::printf("%d", a[2]);
}""", (2, 3, 4, 5, 6), "<", "<=", "bug.array_out_of_bounds", ("bug.off_by_one",)),
    Scenario("structures", "list_advance", "Duyệt danh sách từ đầu qua tất cả node rồi in tổng.", """
struct Node { int value; Node* next; };
int main() { Node last{1, nullptr}, first{@n@, &last}; unsigned sum = 0;
    for (Node* p = &first; p != nullptr; @variant@) { sum += p->value; }
    std::printf("%u", sum);
}""", (3, 4, 5, 6, 7), "p = p->next", "p", "bug.missing_loop_update",
             ("bug.infinite_loop", "bug.wrong_loop_condition"), difficulty="intermediate"),

    Scenario("memory", "array_release", "Cấp phát mảng, in giá trị đã lưu và giải phóng mảng sau khi dùng.", """
int main() { int* a = new int[@n@]; a[0] = @n@;
    std::printf("%d", a[0]); @variant@
}""", (2, 3, 4, 5, 6), "delete[] a;", "", "bug.memory_leak"),
    Scenario("memory", "early_return_release", "In n và giải phóng ô nhớ cả khi thoát sớm.", """
void print_value(int n) { int* p = new int(n);
    if (n > 0) { std::printf("%d", *p); @variant@ return; }
    delete p;
}
int main() { print_value(@n@); }
""", (2, 3, 4, 5, 6), "delete p;", "", "bug.memory_leak", difficulty="intermediate"),
    Scenario("memory", "read_before_release", "In n từ ô nhớ đã cấp phát rồi giải phóng ô nhớ.", """
int main() { int* p = new int(@n@); @variant@ }
""", (2, 3, 4, 5, 6), 'std::printf("%d", *p); delete p;', 'delete p; std::printf("%d", *p);',
             "bug.use_after_free", ("bug.dangling_pointer",)),
    Scenario("memory", "single_owner_release", "In n rồi giải phóng ô nhớ đúng một lần.", """
int main() { int* p = new int(@n@); std::printf("%d", *p); delete p; @variant@ }
""", (2, 3, 4, 5, 6), "", "delete p;", "bug.double_free"),
    Scenario("memory", "malloc_pair", "Dùng malloc để giữ tạm n, in giá trị rồi giải phóng vùng nhớ.", """
int main() { int* p = static_cast<int*>(std::malloc(sizeof *p));
    if (!p) return 1;
    *p = @n@; std::printf("%d", *p); @variant@
}""", (2, 3, 4, 5, 6), "std::free(p);", "", "bug.memory_leak", header="#include <cstdlib>\n"),
)


BENCHMARK_100 = [case for scenario in SCENARIOS for case in scenario.cases()]
