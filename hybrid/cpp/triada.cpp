// Independent validator. Reconstruct in mixed radix instead of Rust's CRT weights.
#include <array>
#include <charconv>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace triada {
constexpr std::array<unsigned,4> mod{15,16,17,31};
using Word = std::array<unsigned,4>;
unsigned parse(std::string_view s) {
    unsigned out{};
    auto [end,ec]=std::from_chars(s.data(),s.data()+s.size(),out);
    if(ec!=std::errc{} || end!=s.data()+s.size()) throw std::invalid_argument("decimal expected");
    return out;
}

void audit(std::string_view line) {
    std::array<std::string_view,8> f{};
    for(std::size_t i=0;i<7;++i) {
        auto sep=line.find(',');
        if(sep==std::string_view::npos) throw std::invalid_argument("missing field");
        f[i]=line.substr(0,sep);
        line.remove_prefix(sep+1);
    }
    f[7]=line;
    unsigned a=parse(f[0]),b=parse(f[1]),limit=parse(f[2]);
    if(limit>=4080 || b>limit || a>limit-b) throw std::out_of_range("score outside bound");
    bool check=f[6]!="-", recorded=f[7]!="-";
    unsigned used=recorded ? parse(f[7]):0;
    if(used>=4080) throw std::out_of_range("recorded result");
    Word w{};
    std::string mismatch;
    for(std::size_t i=0;i<(check ? 4u:3u);++i) {
        w[i]=parse(f[3+i]);
        if(w[i]>=mod[i]) throw std::out_of_range("residue");
        unsigned expected=(a%mod[i]+b%mod[i])%mod[i];
        if(expected!=w[i]) {
            if(!mismatch.empty()) mismatch+=',';
            mismatch+=std::to_string(mod[i]);
        }
    }
    // Merge the residues one at a time. At each step the partial result
    // remains below the product of the moduli already processed.
    unsigned x=w[0],stride=15;
    for(std::size_t i=1;i<3;++i) {
        unsigned n=0;
        while(x%mod[i]!=w[i]) {
            if(++n>=mod[i]) throw std::logic_error("unreachable residue");
            x+=stride;
        }
        stride*=mod[i];
    }
    std::cout << std::boolalpha << "{\"expected\":" << a+b << ",\"decoded\":" << x
              << ",\"range_ok\":" << (x<=limit) << ",\"consistent\":";
    if(check) std::cout << (x%31==w[3]); else std::cout<<"null";
    std::cout << ",\"mismatched_moduli\":[" << mismatch << "],\"matches_operands\":" << mismatch.empty()
              << ",\"used\":" << (recorded ? std::to_string(used):"null") << ",\"used_ok\":";
    if(recorded) std::cout<<(used==a+b); else std::cout<<"null";
    std::cout<<"}\n";
}
}
int main() {
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string s;
    unsigned row=0;
    try {
        while(std::getline(std::cin,s)) {
            ++row;
            if(!s.empty() && s.back()=='\r') s.pop_back();
            if(s.size()>256) throw std::invalid_argument("row too long");
            triada::audit(s);
        }
        return (std::cin.bad() || !std::cout) ? 2:0;
    } catch (const std::exception& e) {
        std::cerr<<"line "<<row<<": "<<e.what()<<'\n';
        return 2;
    }
}
