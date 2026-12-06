.686p
.xmm
.model flat
option casemap:none

EXTERN NativeCheckCandidate:PROC
EXTERN NativeNextCandidate:PROC
EXTERN NativeCompareDone:PROC
EXTERN NativeIndexDone:PROC
EXTERN NativeTrailSample:PROC

.code
PUBLIC CheckCareerPass
PUBLIC ComparePassLimit
PUBLIC ApplyPassIndex
PUBLIC SelectDoorFollowPoint
PUBLIC CareerMask

CheckCareerPass PROC
    mov [ebp - 144h], esi          ; displaced candidate pointer write
    push eax
    push ebx
    push ecx
    push edx

    mov eax, [ebp - 150h]          ; Planner with vector<Candidate>
    mov ebx, [eax + 4]
    sub ebx, [eax]
    shr ebx, 7                    ; 128 bytes per native candidate

    movzx eax, byte ptr [edi + 8ch] ; companion job
    movzx ecx, byte ptr [edi + 8dh] ; companion growth type
    cmp eax, 7
    jae CommonSkill
    cmp ecx, 4
    ja CommonSkill
    shl eax, 8
    mov al, byte ptr [esi + 3]     ; skill ID within this job
    call ReadMask
ReadMask:
    pop edx
    movzx eax, byte ptr [edx + eax + (CareerMask - ReadMask)]
    bt eax, ecx
    setc al
    jmp ComparePass
CommonSkill:
    xor eax, eax
ComparePass:
    cmp dword ptr [ebp - 13ch], ebx
    setb dl
    cmp al, dl
    pop edx
    pop ecx
    pop ebx
    pop eax
    jne NextCandidate
    jmp NativeCheckCandidate
NextCandidate:
    jmp NativeNextCandidate
CheckCareerPass ENDP

ComparePassLimit PROC
    add eax, eax                   ; career skills first, then other skills
    cmp dword ptr [ebp - 13ch], eax
    jmp NativeCompareDone
ComparePassLimit ENDP

ApplyPassIndex PROC
    push edx
    mov edx, ecx                   ; native vector size in bytes
    shr edx, 7
    cmp dword ptr [ebp - 13ch], edx
    jb AddIndex
    sub eax, edx                   ; restart from the same native rotation cursor
AddIndex:
    add eax, dword ptr [ebp - 13ch]
    pop edx
    jmp NativeIndexDone
ApplyPassIndex ENDP

include companion_door_follow.inc

CareerMask LABEL BYTE
END
